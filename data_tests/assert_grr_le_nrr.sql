-- GRR <= NRR in every month (capping only removes expansion).
select month_end,
       sum(capped_arr) / sum(eligible_base_arr) as grr,
       sum(retained_arr) / sum(eligible_base_arr) as nrr
from {{ ref('fct_nrr_account_month') }}
group by month_end
having sum(eligible_base_arr) > 0
    and sum(capped_arr) / sum(eligible_base_arr) > sum(retained_arr) / sum(eligible_base_arr)
