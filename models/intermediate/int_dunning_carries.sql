-- One row per ended subscription followed by another subscription of the same Stripe customer
-- created within 30 days (a dunning cancel and re-subscribe). Every month-end in
-- [gap_start_at, gap_end_at) carries the ended subscription's committed ARR as of one second
-- before it ended: no churn, no new logo. Spine (non-test) customers only.
with subscriptions as (
    select subs.*
    from {{ ref('stg_stripe__subscriptions') }} as subs
    join {{ ref('int_stripe_customer_spine') }} using (stripe_customer_id)
),

gaps as (
    select
        ended.subscription_id,
        ended.stripe_customer_id,
        ended.ended_at as gap_start_at,
        min(next_sub.created_at) as gap_end_at,
        any_value(ended.ended_at - interval 1 second) as valued_at
    from subscriptions as ended
    join subscriptions as next_sub
        on next_sub.stripe_customer_id = ended.stripe_customer_id
        and next_sub.subscription_id <> ended.subscription_id
        and next_sub.created_at > ended.ended_at
        and next_sub.created_at <= ended.ended_at + interval 30 day
    where ended.ended_at is not null
    group by all
),

items as (
    select items.*, prices.unit_amount, prices.billing_interval
    from {{ ref('stg_stripe__subscription_items') }} as items
    join {{ ref('stg_stripe__prices') }} as prices using (price_id)
)

select
    gaps.subscription_id,
    gaps.stripe_customer_id,
    gaps.gap_start_at,
    gaps.gap_end_at,
    coalesce(sum(
        case
            when subs.trial_end_at > gaps.valued_at then 0
            else items.unit_amount * items.quantity
                * case when items.billing_interval = 'month' then 12 else 1 end
                * (100 - case
                    when subs.coupon_id is not null
                        and subs.discount_start_at <= gaps.valued_at
                        and (subs.discount_end_at is null or subs.discount_end_at > gaps.valued_at)
                        then coupons.percent_off
                    else 0
                end)
        end
    ), 0) as carried_arr_micro
from gaps
join subscriptions as subs on subs.subscription_id = gaps.subscription_id
left join items
    on items.subscription_id = gaps.subscription_id
    and items.created_at <= gaps.valued_at
    and (items.ended_at is null or items.ended_at > gaps.valued_at)
left join {{ ref('stg_stripe__coupons') }} as coupons on coupons.coupon_id = subs.coupon_id
where subs.created_at <= gaps.valued_at
group by all
