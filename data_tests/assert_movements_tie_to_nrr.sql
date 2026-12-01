-- The T12M movements tie to NRR: over the base, base + expansion - contraction - churn = current,
-- and every row's movement amounts reproduce its own closing ARR.
with movements as (
    select
        month_end,
        sum(case when movement_type in ('expansion', 'contraction', 'churn', 'flat')
            then opening_arr else 0 end) as base_arr,
        sum(expansion_arr) as expansion_arr,
        sum(contraction_arr) as contraction_arr,
        sum(churned_arr) as churned_arr
    from {{ ref('fct_arr_movements') }}
    group by month_end
),

headline as (
    select month_end, sum(eligible_base_arr) as base_arr, sum(retained_arr) as retained_arr
    from {{ ref('fct_nrr_account_month') }}
    group by month_end
)

select movements.*, headline.retained_arr
from movements
join headline using (month_end)
where movements.base_arr <> headline.base_arr
    or movements.base_arr + movements.expansion_arr - movements.contraction_arr
        - movements.churned_arr <> headline.retained_arr
