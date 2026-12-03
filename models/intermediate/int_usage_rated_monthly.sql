-- One row per spine Stripe customer x usage month with rated usage (minor units of the
-- customer's currency), rated from metering, not from invoices: billable credits of the
-- customer's workspaces by booked month (the event month while it is open; credits that arrive
-- after its close count in the month they arrive, #19; promo credits excluded), less the
-- included credits of the latest platform item overlapping the month (by creation, then id),
-- priced per 1,000 credits at that tier's overage price, rounded half up. Rows with 0 are dropped.
with billable as (
    select
        workspaces.stripe_customer_id,
        cast(usage.booked_month as date) as month_start,
        sum(usage.credits) as billable_credits
    from {{ ref('stg_usage_daily') }} as usage
    join {{ ref('int_stripe_workspace_map') }} as workspaces using (workspace_id)
    where usage.credit_type = 'billable'
    group by all
),

platform_items as (
    select
        subs.stripe_customer_id,
        items.subscription_item_id,
        items.created_at,
        items.ended_at,
        catalog.tier,
        catalog.included_credits_per_month
    from {{ ref('stg_stripe__subscription_items') }} as items
    join {{ ref('stg_stripe__subscriptions') }} as subs using (subscription_id)
    join {{ ref('plan_catalog') }} as catalog
        on catalog.price_id = items.price_id and catalog.component = 'platform'
),

tiered as (
    select
        billable.stripe_customer_id,
        months.month_index,
        months.month_end,
        billable.billable_credits,
        arg_max(platform_items.tier, (platform_items.created_at, platform_items.subscription_item_id))
            as tier,
        arg_max(
            platform_items.included_credits_per_month,
            (platform_items.created_at, platform_items.subscription_item_id)
        ) as included_credits
    from billable
    join {{ ref('int_month_ends') }} as months on months.month_start = billable.month_start
    join platform_items
        on platform_items.stripe_customer_id = billable.stripe_customer_id
        and platform_items.created_at <= months.month_end_at
        and (platform_items.ended_at is null or platform_items.ended_at > months.month_start_at)
    group by all
),

rated as (
    select
        tiered.*,
        spine.currency,
        greatest(0, tiered.billable_credits - tiered.included_credits) as overage_credits,
        (greatest(0, tiered.billable_credits - tiered.included_credits)
            * overage.overage_per_1k_credits + 500) // 1000 as usage_amount_minor
    from tiered
    join {{ ref('int_stripe_customer_spine') }} as spine using (stripe_customer_id)
    join {{ ref('plan_catalog') }} as overage
        on overage.component = 'overage'
        and overage.tier = tiered.tier
        and overage.currency = spine.currency
)

select
    stripe_customer_id,
    month_index,
    month_end,
    currency,
    tier,
    billable_credits,
    included_credits,
    overage_credits,
    usage_amount_minor
from rated
where usage_amount_minor > 0
