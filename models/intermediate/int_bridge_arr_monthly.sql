{{ config(materialized='table') }}
-- Materialized as a table: read twice by fct_nrr_bridge.
-- One row per bridge view x key x month-end with ARR > 0 at the month's own rates or at M-12
-- rates. The nine views of the naive -> governed bridge, each changing one thing (order locked
-- in #1):
--   0 naive      Stripe customer, subscription items only, test accounts included
--   1 excl_test  test / internal customers removed
--   2 company    duplicate Stripe customers merged (canonical HubSpot company)
--   3 parent     rolled up to the parent account
--   4 dunning    + dunning continuity
--   5 manual     + sales-led manual invoices
--   6 usage      + rated usage, T3M x 4
--   7 reseller   + reseller statements, net of margin
--   8 governed   same amounts as 7; NRR reads it at constant currency (arr_constant)
-- From view 3 on, a parent account a reviewed acquisition took over counts under its acquirer
-- from 12 months after the month of the acquisition (int_parent_acquisitions, #19).
with months as (
    select * from {{ ref('int_month_ends') }}
),

governed as (
    select
        revenue_source, hubspot_company_id, parent_account_id, currency, month_index,
        sum(committed_arr_micro) as committed_arr_micro,
        sum(usage_amount_minor) as usage_amount_minor
    from {{ ref('int_revenue_lines') }}
    group by all
),

atoms as (
    select 0 as bridge_step, 'naive' as bridge_view, stripe_customer_id as bridge_key, currency,
           month_index, committed_arr_micro, cast(0 as bigint) as usage_amount_minor
    from {{ ref('int_subscription_arr_monthly') }}
    union all
    select 1, 'excl_test', stripe_customer_id, currency, month_index, committed_arr_micro, 0
    from {{ ref('int_subscription_arr_monthly') }}
    where not is_test
    union all
    select 2, 'company', hubspot_company_id, currency, month_index, committed_arr_micro, 0
    from governed where revenue_source = 'subscription'
    union all
    select 3, 'parent', parent_account_id, currency, month_index, committed_arr_micro, 0
    from governed where revenue_source = 'subscription'
    union all
    select 4, 'dunning', parent_account_id, currency, month_index, committed_arr_micro, 0
    from governed where revenue_source in ('subscription', 'dunning_carry')
    union all
    select 5, 'manual', parent_account_id, currency, month_index, committed_arr_micro, 0
    from governed where revenue_source in ('subscription', 'dunning_carry', 'manual_invoice')
    union all
    select 6, 'usage', parent_account_id, currency, month_index, committed_arr_micro,
           usage_amount_minor
    from governed where revenue_source <> 'reseller'
    union all
    select 7, 'reseller', parent_account_id, currency, month_index, committed_arr_micro,
           usage_amount_minor
    from governed
    union all
    select 8, 'governed', parent_account_id, currency, month_index, committed_arr_micro,
           usage_amount_minor
    from governed
),

spread as (
    -- committed ARR counts at its month-end; a month's usage counts toward M, M+1 and M+2 (T3M)
    select bridge_step, bridge_view, bridge_key, currency, month_index, committed_arr_micro,
           cast(0 as bigint) as usage_amount_minor
    from atoms
    where committed_arr_micro <> 0
    union all
    select atoms.bridge_step, atoms.bridge_view, atoms.bridge_key, atoms.currency,
           months.month_index, 0, atoms.usage_amount_minor
    from atoms
    join months on months.month_index between atoms.month_index and atoms.month_index + 2
    where atoms.usage_amount_minor <> 0
),

rolled_up as (
    -- parent views (3 on): the parent account as it stands at the month
    select
        spread.* replace (
            coalesce(acquisitions.acquirer_parent_account_id, spread.bridge_key) as bridge_key
        )
    from spread
    join months using (month_index)
    left join {{ ref('int_parent_acquisitions') }} as acquisitions
        on spread.bridge_step >= 3
        and acquisitions.parent_account_id = spread.bridge_key
        and months.month_start >= acquisitions.rollup_month_start
),

local_amounts as (
    select
        bridge_step, bridge_view, bridge_key, currency, month_index,
        sum(committed_arr_micro) as committed_arr_micro,
        4 * sum(usage_amount_minor) as usage_arr_minor
    from rolled_up
    group by all
),

converted as (
    select
        local_amounts.bridge_step,
        local_amounts.bridge_view,
        local_amounts.bridge_key,
        local_amounts.month_index,
        months.month_end,
        round(sum(local_amounts.committed_arr_micro * current_rate.usd_per_unit * 0.0001), 2)
            + round(sum(local_amounts.usage_arr_minor * current_rate.usd_per_unit * 0.01), 2)
            as arr_reported,
        round(sum(local_amounts.committed_arr_micro * prior_rate.usd_per_unit * 0.0001), 2)
            + round(sum(local_amounts.usage_arr_minor * prior_rate.usd_per_unit * 0.01), 2)
            as arr_constant
    from local_amounts
    join months using (month_index)
    join {{ ref('stg_fx_daily') }} as current_rate
        on current_rate.date_day = months.month_end
        and current_rate.currency = local_amounts.currency
    left join months as prior_month on prior_month.month_index = months.month_index - 12
    left join {{ ref('stg_fx_daily') }} as prior_rate
        on prior_rate.date_day = prior_month.month_end
        and prior_rate.currency = local_amounts.currency
    group by all
)

select *
from converted
where arr_reported > 0 or arr_constant > 0
