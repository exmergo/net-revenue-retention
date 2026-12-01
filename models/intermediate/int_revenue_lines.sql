{{ config(materialized='table') }}
-- Materialized as a table: read by every mart and the bridge, and too heavy to profile as a view (the spine underneath recurses).
-- One row per revenue source line x month-end, every amount resolved to its parent account, in
-- the line's own currency. Governed: test customers never appear (all Stripe lines go through the
-- spine). Two amount columns, never mixed:
--   committed_arr_micro  an ARR balance at the month-end, micro units (minor x 100)
--   usage_amount_minor   usage of the service month, minor units (ARR applies T3M x 4 later)
-- Sources: `subscription`, `dunning_carry`, `manual_invoice`, `usage_metering`, `reseller`.
with spine as (
    select * from {{ ref('int_stripe_customer_spine') }}
),

months as (
    select * from {{ ref('int_month_ends') }}
),

subscription_lines as (
    select
        'subscription' as revenue_source,
        sub_arr.subscription_id as source_id,
        sub_arr.stripe_customer_id,
        sub_arr.month_index,
        sub_arr.month_end,
        sub_arr.committed_arr_micro,
        cast(0 as bigint) as usage_amount_minor
    from {{ ref('int_subscription_arr_monthly') }} as sub_arr
    where not sub_arr.is_test
),

carry_lines as (
    select
        'dunning_carry',
        carries.subscription_id,
        carries.stripe_customer_id,
        months.month_index,
        months.month_end,
        carries.carried_arr_micro,
        cast(0 as bigint)
    from {{ ref('int_dunning_carries') }} as carries
    join months
        on months.month_end_at >= carries.gap_start_at
        and months.month_end_at < carries.gap_end_at
    where carries.carried_arr_micro <> 0
),

manual_lines as (
    -- (amount - discount) x 12 / calendar months of the line period, at each month-end inside
    -- [period start, period end); void (and uncollectible) invoices are excluded
    select
        'manual_invoice',
        lines.invoice_line_id,
        invoices.stripe_customer_id,
        months.month_index,
        months.month_end,
        (lines.amount - lines.discount_amount) * 12 * 100
            // ((year(lines.period_end_at) * 12 + month(lines.period_end_at))
                - (year(lines.period_start_at) * 12 + month(lines.period_start_at))),
        cast(0 as bigint)
    from {{ ref('stg_stripe__invoice_lines') }} as lines
    join {{ ref('stg_stripe__invoices') }} as invoices using (invoice_id)
    join months
        on months.month_end_at >= lines.period_start_at
        and months.month_end_at < lines.period_end_at
    where lines.kind = 'manual'
        and invoices.status in ('paid', 'open')
),

usage_lines as (
    select
        'usage_metering',
        rated.stripe_customer_id,
        rated.stripe_customer_id,
        rated.month_index,
        rated.month_end,
        cast(0 as bigint),
        rated.usage_amount_minor
    from {{ ref('int_usage_rated_monthly') }} as rated
),

stripe_lines as (
    select
        stripe.*,
        case when stripe.revenue_source = 'usage_metering' then 'usage' else 'committed' end
            as component,
        spine.currency,
        spine.hubspot_company_id,
        spine.parent_account_id,
        cast(null as varchar) as reseller
    from (
        select * from subscription_lines
        union all select * from carry_lines
        union all select * from manual_lines
        union all select * from usage_lines
    ) as stripe
    join spine using (stripe_customer_id)
),

reseller_lines as (
    select
        'reseller' as revenue_source,
        lines.reseller_line_id as source_id,
        cast(null as varchar) as stripe_customer_id,
        months.month_index,
        months.month_end,
        case when lines.is_committed then lines.net_minor * 12 * 100 else 0 end
            as committed_arr_micro,
        case when lines.is_committed then 0 else lines.net_minor end as usage_amount_minor,
        case when lines.is_committed then 'committed' else 'usage' end as component,
        lines.currency,
        cast(null as varchar) as hubspot_company_id,
        name_map.parent_account_id,
        lines.reseller
    from {{ ref('int_reseller_lines') }} as lines
    join {{ ref('int_reseller_customer_map') }} as name_map using (reseller, end_customer_name)
    join months on months.month_start = lines.period_month
)

select
    md5(revenue_source || '|' || source_id || '|' || cast(month_index as varchar)) as revenue_line_id,
    revenue_source,
    source_id,
    component,
    stripe_customer_id,
    hubspot_company_id,
    parent_account_id,
    reseller,
    currency,
    month_index,
    month_end,
    committed_arr_micro,
    usage_amount_minor
from (
    select * from stripe_lines
    union all by name
    select * from reseller_lines
)
