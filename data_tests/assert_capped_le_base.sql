-- GRR caps each base parent at its base: capped ARR never exceeds base ARR, nor current ARR.
select parent_account_id, month_end
from {{ ref('fct_nrr_account_month') }}
where capped_arr > eligible_base_arr
    or capped_arr > retained_arr
    or capped_arr_reported > eligible_base_arr
