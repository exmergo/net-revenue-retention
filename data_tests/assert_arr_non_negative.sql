-- ARR is never negative: no balance, base, current, capped or movement amount below 0.
select 'fct_arr_monthly' as model, parent_account_id, month_end
from {{ ref('fct_arr_monthly') }}
where least(arr_committed_reported, arr_usage_reported, arr_reported, arr_reseller_reported,
            coalesce(arr_committed, 0), coalesce(arr_usage, 0), coalesce(arr, 0)) < 0
union all
select 'fct_nrr_account_month', parent_account_id, month_end
from {{ ref('fct_nrr_account_month') }}
where least(base_arr, current_arr, current_arr_reported, retained_arr, capped_arr) < 0
union all
select 'fct_arr_movements', parent_account_id, month_end
from {{ ref('fct_arr_movements') }}
where least(new_arr, reactivation_arr, expansion_arr, contraction_arr, churned_arr) < 0
union all
select 'fct_arr_naive_monthly', stripe_customer_id, month_end
from {{ ref('fct_arr_naive_monthly') }}
where arr_naive < 0
