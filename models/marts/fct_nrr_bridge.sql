-- One row per bridge step x month-end (from the 13th calendar month): the trailing-12-month NRR
-- of each view of the naive -> governed bridge, and the points each step adds to the one before.
-- Views 0-7 read both sides at their own month-end rates; view 8 (governed) reads M at the
-- rates of M-12. Base: keys with ARR > 0 at M-12. naive nrr + sum(delta_pts) / 100 = governed nrr.
-- From view 3 on, the base of month M groups ARR(M-12) as the parent accounts stand at M, as
-- fct_nrr_account_month does (#19): an acquisition joins its acquirer's base once 12 months old.
with bridge as (
    select * from {{ ref('int_bridge_arr_monthly') }}
),

base as (
    select
        bridge.bridge_step,
        bridge.bridge_view,
        coalesce(acquisitions.acquirer_parent_account_id, bridge.bridge_key) as bridge_key,
        months.month_index,
        sum(bridge.arr_reported) as base_arr
    from bridge
    join {{ ref('int_month_ends') }} as months on months.month_index = bridge.month_index + 12
    left join {{ ref('int_parent_acquisitions') }} as acquisitions
        on bridge.bridge_step >= 3
        and acquisitions.parent_account_id = bridge.bridge_key
        and months.month_start >= acquisitions.rollup_month_start
    where arr_reported > 0
    group by all
),

retention as (
    select
        base.bridge_step,
        base.bridge_view,
        base.month_index,
        count(*) as eligible_keys,
        sum(base.base_arr) as base_arr,
        sum(coalesce(
            case when base.bridge_view = 'governed' then cur.arr_constant else cur.arr_reported end,
            0
        )) as current_arr
    from base
    join {{ ref('int_month_ends') }} as months using (month_index)
    left join bridge as cur
        on cur.bridge_step = base.bridge_step
        and cur.bridge_key = base.bridge_key
        and cur.month_index = base.month_index
    group by all
),

labelled as (
    select
        retention.*,
        months.month_end,
        current_arr / base_arr as nrr,
        case bridge_view
            when 'naive' then 'Naive (billing-only calculation)'
            when 'excl_test' then 'Test/internal customers removed'
            when 'company' then 'Duplicate Stripe customers merged'
            when 'parent' then 'Parent rollup'
            when 'dunning' then 'Dunning continuity'
            when 'manual' then 'Sales-led manual invoices included'
            when 'usage' then 'Usage T3Mx4 included'
            when 'reseller' then 'Reseller revenue, net of margin'
            when 'governed' then 'Constant currency'
        end as step_label
    from retention
    join {{ ref('int_month_ends') }} as months using (month_index)
)

select
    md5(cast(month_index as varchar) || '|' || cast(bridge_step as varchar)) as bridge_row_id,
    month_end,
    month_index,
    bridge_step,
    bridge_view,
    step_label,
    eligible_keys,
    cast(base_arr as decimal(18, 2)) as base_arr,
    cast(current_arr as decimal(18, 2)) as current_arr,
    nrr,
    (nrr - lag(nrr) over (partition by month_index order by bridge_step)) * 100 as delta_pts
from labelled
