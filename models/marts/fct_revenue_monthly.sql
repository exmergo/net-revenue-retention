-- One row per parent account x month, for every parent with billed revenue in some month, every
-- month of the calendar (0 before its first and after its last billed month). Monthly billed
-- revenue in USD, the export ai-cost-to-serve reads as its revenue (#1 there; BR-11 here):
--   revenue_committed_usd   committed MRR: the governed committed ARR at the month-end / 12
--                           (subscriptions net of coupons, dunning carries, sales-led manual
--                           invoices, committed reseller lines net of margin)
--   revenue_usage_usd       usage billed for the month: rated overage by usage month (closed at
--                           the end of day 7 of the next month) and reseller credit lines
--   revenue_usd             their sum
--   tier                    the plan tier at the month: the latest platform item (by creation, then
--                           id) live at the month-end on a live subscription of the parent's Stripe
--                           customers, as int_usage_rated_monthly picks the tier it rates; else the
--                           highest tier on the parent's reseller lines of the month; else NULL
-- Same parents, sources and rules as fct_arr_monthly: the spine (test customers never appear),
-- dunning continuity, reviewed acquisitions. A flow, so it converts at the month's average rate
-- (the mean of the forward-filled daily rate, in millionths, rounded half up), each component
-- rounded half up to cents per parent x month after summing currencies. Integer arithmetic, so the
-- generator's reference implementation is reproduced to the cent.
with months as (
    select * from {{ ref('int_month_ends') }}
),

average_rates as (
    select
        months.month_index,
        fx.currency,
        (2 * sum(cast(fx.usd_per_unit * 1000000 as bigint)) + count(*)) // (2 * count(*))
            as usd_per_unit_micro
    from {{ ref('stg_fx_daily') }} as fx
    join months on fx.date_day between months.month_start and months.month_end
    group by all
),

local_amounts as (
    select
        coalesce(acquisitions.acquirer_parent_account_id, lines.parent_account_id)
            as parent_account_id,
        lines.currency,
        lines.month_index,
        sum(lines.committed_arr_micro) as committed_arr_micro,
        sum(lines.usage_amount_minor) as usage_amount_minor
    from {{ ref('int_revenue_lines') }} as lines
    join months using (month_index)
    left join {{ ref('int_parent_acquisitions') }} as acquisitions
        on acquisitions.parent_account_id = lines.parent_account_id
        and months.month_start >= acquisitions.rollup_month_start
    group by all
),

converted as (
    -- committed: micro units (minor x 100) x millionths / 12 -> cents; usage: minor x millionths
    select
        local_amounts.parent_account_id,
        local_amounts.month_index,
        (sum(cast(local_amounts.committed_arr_micro as hugeint) * rates.usd_per_unit_micro)
            + 600000000) // 1200000000 as committed_cents,
        (sum(cast(local_amounts.usage_amount_minor as hugeint) * rates.usd_per_unit_micro)
            + 500000) // 1000000 as usage_cents
    from local_amounts
    join average_rates as rates using (month_index, currency)
    group by all
),

platform_tiers as (
    select
        coalesce(acquisitions.acquirer_parent_account_id, spine.parent_account_id)
            as parent_account_id,
        months.month_index,
        arg_max(catalog.tier, (items.created_at, items.subscription_item_id)) as tier
    from {{ ref('stg_stripe__subscription_items') }} as items
    join {{ ref('stg_stripe__subscriptions') }} as subs using (subscription_id)
    join {{ ref('int_stripe_customer_spine') }} as spine using (stripe_customer_id)
    join {{ ref('plan_catalog') }} as catalog
        on catalog.price_id = items.price_id and catalog.component = 'platform'
    join months
        on subs.created_at <= months.month_end_at
        and (subs.ended_at is null or subs.ended_at > months.month_end_at)
        and items.created_at <= months.month_end_at
        and (items.ended_at is null or items.ended_at > months.month_end_at)
    left join {{ ref('int_parent_acquisitions') }} as acquisitions
        on acquisitions.parent_account_id = spine.parent_account_id
        and months.month_start >= acquisitions.rollup_month_start
    group by all
),

reseller_tiers as (
    select
        coalesce(acquisitions.acquirer_parent_account_id, name_map.parent_account_id)
            as parent_account_id,
        months.month_index,
        arg_max(
            lines.tier,
            case lines.tier when 'imperium' then 3 when 'landsraad' then 2 when 'sietch' then 1 end
        ) as tier
    from {{ ref('int_reseller_lines') }} as lines
    join {{ ref('int_reseller_customer_map') }} as name_map using (reseller, end_customer_name)
    join months on months.month_start = lines.period_month
    left join {{ ref('int_parent_acquisitions') }} as acquisitions
        on acquisitions.parent_account_id = name_map.parent_account_id
        and months.month_start >= acquisitions.rollup_month_start
    group by all
),

billed_parents as (
    select distinct parent_account_id
    from converted
    where committed_cents + usage_cents <> 0
)

select
    billed_parents.parent_account_id,
    months.month_start,
    months.month_index,
    billed_parents.parent_account_id like 'UNMAPPED-%' as is_unmapped_placeholder,
    cast(coalesce(converted.committed_cents, 0) / 100 as decimal(18, 2)) as revenue_committed_usd,
    cast(coalesce(converted.usage_cents, 0) / 100 as decimal(18, 2)) as revenue_usage_usd,
    cast((coalesce(converted.committed_cents, 0) + coalesce(converted.usage_cents, 0)) / 100
        as decimal(18, 2)) as revenue_usd,
    coalesce(platform_tiers.tier, reseller_tiers.tier) as tier
from billed_parents
cross join months
left join converted
    on converted.parent_account_id = billed_parents.parent_account_id
    and converted.month_index = months.month_index
left join platform_tiers
    on platform_tiers.parent_account_id = billed_parents.parent_account_id
    and platform_tiers.month_index = months.month_index
left join reseller_tiers
    on reseller_tiers.parent_account_id = billed_parents.parent_account_id
    and reseller_tiers.month_index = months.month_index
