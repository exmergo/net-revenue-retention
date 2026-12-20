-- The resellers' workspace register (BR-12): one row per workspace a partner serves, with the
-- end customer named as on the partner's statements. Workspace ids are normalized as usage
-- metering's are (trimmed, lowercased, '-' -> '_'); the end-customer name is kept as written,
-- because int_reseller_customer_map resolves names exactly as the statements wrote them.
with source as (
    select * from {{ source('raw', 'reseller_workspaces') }}
)

select
    lower(trim(reseller)) as reseller,
    end_customer as end_customer_name,
    replace(lower(trim(workspace_id)), '-', '_') as workspace_id
from source
