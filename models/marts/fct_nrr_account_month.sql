-- One row per paying parent account x month-end, for every month with an M-12 (from the 13th
-- month of the calendar) from the parent's first paid month on. Trailing-12-month NRR at the
-- parent account, constant currency:
--   base_arr      ARR(M-12), at the month-end rates of M-12
--   current_arr   ARR(M), at the same M-12 rates (current_arr_reported: at M's own rates)
--   in the NRR base (`is_eligible`) when base_arr > 0, i.e. first paid month <= M-12
-- retained_* and capped_* are the base's numerators (0 outside the base), so NRR, GRR and their
-- variants are plain sums: nrr = sum(retained_arr) / sum(base_arr). A parent paying for under 12
-- months is outside the headline; its net expansion since first paid is measured at the rates of
-- its first paid month and labelled not-in-headline.
-- Acquisitions (#19): the base of month M groups ARR(M-12) as the parents stand at M, so a
-- company counts under the parent it had at M-12 on both sides; an acquired parent account joins
-- its acquirer's base only once the acquisition is 12 months old, and M&A is never expansion.
with arr as (
    select * from {{ ref('fct_arr_monthly') }}
),

parents as (
    select parent_account_id, first_paid_month
    from {{ ref('dim_parent_account') }}
    where first_paid_month is not null
),

months as (
    select * from {{ ref('int_month_ends') }}
),

base as (
    -- ARR(M-12) of each parent as grouped at M: a parent account whose acquisition is 12 months
    -- old at M counts in its acquirer's base; every other parent is its own base
    select
        coalesce(acquisitions.acquirer_parent_account_id, prior.parent_account_id)
            as parent_account_id,
        months.month_index,
        cast(sum(prior.arr_reported) as decimal(18, 2)) as arr_reported,
        cast(sum(prior.arr_committed_reported) as decimal(18, 2)) as arr_committed_reported
    from arr as prior
    join months on months.month_index = prior.month_index + 12
    left join {{ ref('int_parent_acquisitions') }} as acquisitions
        on acquisitions.parent_account_id = prior.parent_account_id
        and months.month_start >= acquisitions.rollup_month_start
    group by all
),

first_paid as (
    select parents.parent_account_id, months.month_index as first_paid_index, months.month_end
    from parents
    join months on months.month_end = parents.first_paid_month
),

at_first_paid_rates as (
    -- ARR at M converted at the month-end rates of the parent's first paid month
    select
        local_amounts.parent_account_id,
        local_amounts.month_index,
        round(sum(local_amounts.committed_arr_micro * fx.usd_per_unit * 0.0001), 2)
            + round(sum(local_amounts.usage_arr_minor * fx.usd_per_unit * 0.01), 2) as arr
    from {{ ref('int_parent_arr_local_monthly') }} as local_amounts
    join first_paid using (parent_account_id)
    join {{ ref('stg_fx_daily') }} as fx
        on fx.date_day = first_paid.month_end and fx.currency = local_amounts.currency
    group by all
),

account_month as (
    select
        cur.parent_account_id,
        cur.month_end,
        cur.month_index,
        first_paid.first_paid_index,
        prior.arr_reported as base_arr,
        prior.arr_committed_reported as base_arr_committed,
        cur.arr as current_arr,
        cur.arr_committed as current_arr_committed,
        cur.arr_reported as current_arr_reported,
        prior.arr_reported > 0 as is_eligible,
        first_paid.first_paid_index > cur.month_index - 12 as is_under_12_months,
        start_arr.arr_reported as first_paid_arr,
        coalesce(fp_rates.arr, 0) as current_arr_at_first_paid_rates
    from arr as cur
    join first_paid
        on first_paid.parent_account_id = cur.parent_account_id
        and first_paid.first_paid_index <= cur.month_index
    join base as prior
        on prior.parent_account_id = cur.parent_account_id
        and prior.month_index = cur.month_index
    join arr as start_arr
        on start_arr.parent_account_id = cur.parent_account_id
        and start_arr.month_index = first_paid.first_paid_index
    left join at_first_paid_rates as fp_rates
        on fp_rates.parent_account_id = cur.parent_account_id
        and fp_rates.month_index = cur.month_index
),

measured as (
    select
        *,
        case when is_eligible then current_arr else 0 end as retained_arr,
        case when is_eligible then current_arr_committed else 0 end as retained_arr_committed,
        case when is_eligible then current_arr_reported else 0 end as retained_arr_reported,
        case when is_eligible then least(current_arr, base_arr) else 0 end as capped_arr,
        case when is_eligible then least(current_arr_reported, base_arr) else 0 end
            as capped_arr_reported,
        case when is_eligible then base_arr else 0 end as eligible_base_arr,
        case when is_eligible then base_arr_committed else 0 end as eligible_base_arr_committed
    from account_month
)

select
    parent_account_id,
    month_end,
    month_index,
    case
        when is_eligible then 'headline'
        when is_under_12_months then 'not_in_headline'
        else 'outside_base'
    end as nrr_scope,
    is_eligible,
    is_eligible and current_arr > 0 as is_retained,
    is_under_12_months,
    base_arr,
    base_arr_committed,
    current_arr,
    current_arr_committed,
    current_arr_reported,
    eligible_base_arr,
    eligible_base_arr_committed,
    retained_arr,
    retained_arr_committed,
    retained_arr_reported,
    capped_arr,
    capped_arr_reported,
    case when is_eligible then current_arr / base_arr end as account_nrr,
    case
        when not is_eligible then null
        when current_arr = 0 then 'churned'
        when current_arr / base_arr > 1.10 then 'expanding'
        when current_arr / base_arr < 0.90 then 'contracting'
        else 'stable'
    end as account_class,
    case when is_eligible then current_arr - base_arr end as delta_arr,
    -- points of the month's NRR this parent contributes: (current - base) / total base x 100
    case when is_eligible then (current_arr - base_arr) * 100.0
        / sum(eligible_base_arr) over (partition by month_index) end as contribution_pts,
    case when is_under_12_months then first_paid_arr end as first_paid_arr,
    case when is_under_12_months then current_arr_at_first_paid_rates end
        as current_arr_at_first_paid_rates,
    case when is_under_12_months and first_paid_arr > 0
        then current_arr_at_first_paid_rates / first_paid_arr end as since_first_paid_ratio
from measured
