-- One row per Stripe subscription x month-end with committed ARR, in micro units (minor x 100,
-- exact under percentage coupons) of the customer's currency. Billing level: test customers are
-- included and flagged, because the naive calculation keeps them; governed models go through the
-- spine, which drops them.
-- Per active item at the month-end instant: unit_amount x quantity x (12 if monthly else 1)
-- x (100 - percent_off while the discount is active). A subscription in trial contributes 0.
with subscriptions as (
    select subs.*, customers.is_test, customers.currency as customer_currency
    from {{ ref('stg_stripe__subscriptions') }} as subs
    join {{ ref('stg_stripe__customers') }} as customers using (stripe_customer_id)
),

items as (
    select items.*, prices.unit_amount, prices.billing_interval
    from {{ ref('stg_stripe__subscription_items') }} as items
    join {{ ref('stg_stripe__prices') }} as prices using (price_id)
),

months as (
    select * from {{ ref('int_month_ends') }}
),

arr as (
    select
        subscriptions.subscription_id,
        subscriptions.stripe_customer_id,
        subscriptions.is_test,
        subscriptions.customer_currency as currency,
        months.month_index,
        months.month_end,
        sum(
            items.unit_amount * items.quantity
            * case when items.billing_interval = 'month' then 12 else 1 end
            * (100 - case
                when subscriptions.coupon_id is not null
                    and subscriptions.discount_start_at <= months.month_end_at
                    and (subscriptions.discount_end_at is null
                         or subscriptions.discount_end_at > months.month_end_at)
                    then coupons.percent_off
                else 0
            end)
        ) as committed_arr_micro
    from subscriptions
    join items on items.subscription_id = subscriptions.subscription_id
    join months
        on subscriptions.created_at <= months.month_end_at
        and (subscriptions.ended_at is null or subscriptions.ended_at > months.month_end_at)
        and items.created_at <= months.month_end_at
        and (items.ended_at is null or items.ended_at > months.month_end_at)
        and not coalesce(subscriptions.trial_end_at > months.month_end_at, false)
    left join {{ ref('stg_stripe__coupons') }} as coupons on coupons.coupon_id = subscriptions.coupon_id
    group by all
)

select * from arr
where committed_arr_micro <> 0
