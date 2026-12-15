-- One row per workspace on the resellers' register that no Stripe customer lists (BR-12), resolved
-- to a parent through int_reseller_customer_map: the end customer as the partner names it, so a
-- workspace's usage lands on the parent its statement lines land on. A name the statements never
-- carried goes to the reseller's placeholder parent, as an unmatched statement name does. A
-- workspace a Stripe customer also lists keeps that mapping (int_stripe_workspace_map).
with register as (
    select * from {{ ref('stg_reseller__workspaces') }}
),

stripe as (
    select workspace_id from {{ ref('int_stripe_workspace_map') }}
),

names as (
    select reseller, end_customer_name, parent_account_id, resolved_by
    from {{ ref('int_reseller_customer_map') }}
)

select
    register.workspace_id,
    register.reseller,
    coalesce(names.resolved_by, 'placeholder') as resolved_by,
    coalesce(names.parent_account_id, 'UNMAPPED-' || upper(register.reseller)) as parent_account_id
from register
left join names
    on names.reseller = register.reseller
    and names.end_customer_name = register.end_customer_name
where register.workspace_id not in (select workspace_id from stripe)
