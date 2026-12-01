-- One row per Stripe customer x month-end, from the customer's first month with naive ARR > 0 to
-- the end of the calendar: the billing-only calculation the governed numbers are bridged from.
-- Stripe customer grain, subscription items only (annual / 12 x 12, coupons applied, trials 0),
-- no dunning carry, no manual invoices, no usage, no resellers, month-end spot FX, and test
-- accounts included (flagged). Described as a billing-only calculation, never as any vendor's.
with months as (
    select * from {{ ref('int_month_ends') }}
),

customer_month as (
    select
        sub_arr.stripe_customer_id,
        sub_arr.month_index,
        round(sum(sub_arr.committed_arr_micro) * any_value(fx.usd_per_unit) * 0.0001, 2) as arr_naive
    from {{ ref('int_subscription_arr_monthly') }} as sub_arr
    join months using (month_index)
    join {{ ref('stg_fx_daily') }} as fx
        on fx.date_day = months.month_end and fx.currency = sub_arr.currency
    group by all
),

first_month as (
    select stripe_customer_id, min(month_index) as first_month_index
    from customer_month
    where arr_naive > 0
    group by all
),

grid as (
    select first_month.stripe_customer_id, months.month_index, months.month_end
    from first_month
    join months on months.month_index >= first_month.first_month_index
),

balances as (
    select
        grid.stripe_customer_id,
        grid.month_end,
        grid.month_index,
        customers.is_test,
        customers.currency,
        cast(coalesce(customer_month.arr_naive, 0) as decimal(18, 2)) as arr_naive,
        cast(coalesce(lag(customer_month.arr_naive, 12) over (
            partition by grid.stripe_customer_id order by grid.month_index
        ), 0) as decimal(18, 2)) as arr_naive_prior_year
    from grid
    join {{ ref('stg_stripe__customers') }} as customers using (stripe_customer_id)
    left join customer_month using (stripe_customer_id, month_index)
)

select
    *,
    -- the naive NRR base at M: customers with naive ARR > 0 at M-12 (spot rates of M-12)
    arr_naive_prior_year > 0 as is_in_naive_base,
    case when arr_naive_prior_year > 0 then arr_naive_prior_year else 0 end as naive_base_arr,
    case when arr_naive_prior_year > 0 then arr_naive else 0 end as naive_retained_arr
from balances
