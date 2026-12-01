-- One row per parent account x currency x month-end with a non-zero balance, in local currency:
-- committed ARR at the month-end (micro units) and usage ARR = 4 x usage of months M-2, M-1, M
-- (minor units). The reseller-sourced part of each is carried separately for the
-- unmapped-reseller share. Conversion to USD happens per parent x month x component downstream.
with monthly as (
    select
        parent_account_id,
        currency,
        month_index,
        sum(committed_arr_micro) as committed_arr_micro,
        sum(usage_amount_minor) as usage_amount_minor,
        sum(case when revenue_source = 'reseller' then committed_arr_micro else 0 end)
            as reseller_committed_arr_micro,
        sum(case when revenue_source = 'reseller' then usage_amount_minor else 0 end)
            as reseller_usage_amount_minor
    from {{ ref('int_revenue_lines') }}
    group by all
),

grid as (
    select keys.parent_account_id, keys.currency, months.month_index, months.month_end
    from (select distinct parent_account_id, currency from monthly) as keys
    cross join {{ ref('int_month_ends') }} as months
),

windowed as (
    select
        grid.parent_account_id,
        grid.currency,
        grid.month_index,
        grid.month_end,
        coalesce(monthly.committed_arr_micro, 0) as committed_arr_micro,
        4 * sum(coalesce(monthly.usage_amount_minor, 0)) over trailing_3 as usage_arr_minor,
        coalesce(monthly.reseller_committed_arr_micro, 0) as reseller_committed_arr_micro,
        4 * sum(coalesce(monthly.reseller_usage_amount_minor, 0)) over trailing_3
            as reseller_usage_arr_minor
    from grid
    left join monthly using (parent_account_id, currency, month_index)
    window trailing_3 as (
        partition by grid.parent_account_id, grid.currency
        order by grid.month_index
        rows between 2 preceding and current row
    )
)

select *
from windowed
where committed_arr_micro <> 0 or usage_arr_minor <> 0
