-- One row per credit note. Staged and reported, read by no ARR model: credit notes do not adjust
-- ARR (locked on #1, see docs/requests/002-staging.md).
with source as (
    select * from {{ source('raw', 'stripe_credit_notes') }}
)

select
    id as credit_note_id,
    invoice as invoice_id,
    customer as stripe_customer_id,
    amount,
    lower(currency) as currency,
    reason,
    status,
    make_timestamp(created * 1000000) as created_at
from source
