-- The bridge sums from naive to governed in every month: naive NRR + sum of the steps' points
-- / 100 = governed NRR; the governed step equals the headline of fct_nrr_account_month and the
-- naive step equals the naive NRR of fct_arr_naive_monthly.
with bridge as (
    select
        month_end,
        max(case when bridge_view = 'naive' then nrr end) as naive_nrr,
        max(case when bridge_view = 'governed' then nrr end) as governed_nrr,
        sum(coalesce(delta_pts, 0)) as total_pts,
        count(*) as steps
    from {{ ref('fct_nrr_bridge') }}
    group by month_end
),

headline as (
    select month_end, sum(retained_arr) / sum(eligible_base_arr) as nrr
    from {{ ref('fct_nrr_account_month') }}
    group by month_end
),

naive as (
    select month_end, sum(naive_retained_arr) / sum(naive_base_arr) as nrr
    from {{ ref('fct_arr_naive_monthly') }}
    where naive_base_arr > 0
    group by month_end
)

select bridge.*, headline.nrr as headline_nrr, naive.nrr as naive_fact_nrr
from bridge
left join headline using (month_end)
left join naive using (month_end)
where bridge.steps <> 9
    or abs(bridge.naive_nrr + bridge.total_pts / 100 - bridge.governed_nrr) > 1e-9
    or headline.nrr is null or abs(bridge.governed_nrr - headline.nrr) > 1e-9
    or naive.nrr is null or abs(bridge.naive_nrr - naive.nrr) > 1e-9
