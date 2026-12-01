-- One row per usage workspace that belongs to a spine (non-test) Stripe customer, from
-- `metadata.workspace_id` (split on ',', trimmed, lowercased, '-' -> '_'). Reseller workspaces
-- have no Stripe customer: their usage arrives in the reseller statements.
with customers as (
    select stripe_customer_id, unnest(workspace_ids) as workspace_id
    from {{ ref('stg_stripe__customers') }}
    where not is_test
)

select customers.workspace_id, customers.stripe_customer_id, spine.parent_account_id
from customers
join {{ ref('int_stripe_customer_spine') }} as spine using (stripe_customer_id)
