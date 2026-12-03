-- One row per parent account x month-end, for every parent with ARR > 0 in some month, every
-- month of the calendar (0 before its first and after its last paid month). USD, rounded half up
-- to cents per parent x month x component (committed, usage) after summing currencies:
--   *_reported   at the month's own month-end rates (reported currency)
--   arr, arr_committed, arr_usage   at the month-end rates of M-12 (constant currency: the
--                governed basis of NRR); NULL in the first 12 months, which have no M-12
-- A parent account a reviewed acquisition took over counts in its acquirer's row from 12 months
-- after the month of the acquisition (int_parent_acquisitions, #19); until then it is its own.
with months as (
    select * from {{ ref('int_month_ends') }}
),

rates as (
    select date_day, currency, usd_per_unit from {{ ref('stg_fx_daily') }}
),

local_amounts as (
    select
        amounts.* replace (
            coalesce(acquisitions.acquirer_parent_account_id, amounts.parent_account_id)
                as parent_account_id
        ),
        current_rate.usd_per_unit as rate_reported,
        prior_rate.usd_per_unit as rate_constant
    from {{ ref('int_parent_arr_local_monthly') }} as amounts
    join months using (month_index)
    left join {{ ref('int_parent_acquisitions') }} as acquisitions
        on acquisitions.parent_account_id = amounts.parent_account_id
        and months.month_start >= acquisitions.rollup_month_start
    join rates as current_rate
        on current_rate.date_day = months.month_end and current_rate.currency = amounts.currency
    left join months as prior_month on prior_month.month_index = months.month_index - 12
    left join rates as prior_rate
        on prior_rate.date_day = prior_month.month_end and prior_rate.currency = amounts.currency
),

converted as (
    select
        parent_account_id,
        month_index,
        round(sum(committed_arr_micro * rate_reported * 0.0001), 2) as arr_committed_reported,
        round(sum(usage_arr_minor * rate_reported * 0.01), 2) as arr_usage_reported,
        round(sum(committed_arr_micro * rate_constant * 0.0001), 2) as arr_committed,
        round(sum(usage_arr_minor * rate_constant * 0.01), 2) as arr_usage,
        round(sum(reseller_committed_arr_micro * rate_reported * 0.0001), 2)
            + round(sum(reseller_usage_arr_minor * rate_reported * 0.01), 2) as arr_reseller_reported
    from local_amounts
    group by all
),

paying_parents as (
    select distinct parent_account_id
    from converted
    where arr_committed_reported + arr_usage_reported > 0
),

grid as (
    select paying_parents.parent_account_id, months.month_index, months.month_end
    from paying_parents
    cross join months
),

balances as (
    select
        grid.parent_account_id,
        grid.month_end,
        grid.month_index,
        grid.parent_account_id like 'UNMAPPED-%' as is_unmapped_placeholder,
        cast(coalesce(converted.arr_committed_reported, 0) as decimal(18, 2))
            as arr_committed_reported,
        cast(coalesce(converted.arr_usage_reported, 0) as decimal(18, 2)) as arr_usage_reported,
        cast(coalesce(converted.arr_committed_reported, 0)
            + coalesce(converted.arr_usage_reported, 0) as decimal(18, 2)) as arr_reported,
        case when grid.month_index >= 12
            then cast(coalesce(converted.arr_committed, 0) as decimal(18, 2)) end as arr_committed,
        case when grid.month_index >= 12
            then cast(coalesce(converted.arr_usage, 0) as decimal(18, 2)) end as arr_usage,
        case when grid.month_index >= 12
            then cast(coalesce(converted.arr_committed, 0) + coalesce(converted.arr_usage, 0)
                as decimal(18, 2)) end as arr,
        cast(coalesce(converted.arr_reseller_reported, 0) as decimal(18, 2))
            as arr_reseller_reported
    from grid
    left join converted using (parent_account_id, month_index)
)

select
    *,
    arr_reported > 0 as is_active,
    -- the five largest parents of the month by reported ARR (ties: higher parent id first),
    -- ranked once over all parents
    row_number() over (
        partition by month_index order by arr_reported desc, parent_account_id desc
    ) <= 5 as is_top5
from balances
