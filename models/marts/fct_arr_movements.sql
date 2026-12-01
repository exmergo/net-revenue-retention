-- One row per parent account x month-end with ARR at M-12 or at M: the trailing-12-month ARR
-- movement, tied to NRR, in constant currency (M-12 rates). For a parent in the NRR base:
-- expansion = current - base, contraction = base - current (current > 0), churn = base
-- (current = 0); outside the base: `new` when first paid after M-12, `reactivation` when it
-- paid before M-12 but had no ARR at M-12. So base + expansion - contraction - churn = current
-- over the base, and NRR = 1 + (expansion - contraction - churn) / base.
with account_month as (
    select * from {{ ref('fct_nrr_account_month') }}
    where base_arr > 0 or current_arr > 0
)

select
    parent_account_id,
    month_end,
    month_index,
    case
        when is_eligible and current_arr = 0 then 'churn'
        when is_eligible and current_arr > base_arr then 'expansion'
        when is_eligible and current_arr < base_arr then 'contraction'
        when is_eligible then 'flat'
        when is_under_12_months then 'new'
        else 'reactivation'
    end as movement_type,
    base_arr as opening_arr,
    current_arr as closing_arr,
    case when not is_eligible and is_under_12_months then current_arr else 0 end as new_arr,
    case when not is_eligible and not is_under_12_months then current_arr else 0 end
        as reactivation_arr,
    case when is_eligible and current_arr > base_arr then current_arr - base_arr else 0 end
        as expansion_arr,
    case when is_eligible and current_arr > 0 and current_arr < base_arr
        then base_arr - current_arr else 0 end as contraction_arr,
    case when is_eligible and current_arr = 0 then base_arr else 0 end as churned_arr
from account_month
