-- One row per Stripe invoice. Amounts in minor units.
with source as (
    select * from {{ source('raw', 'stripe_invoices') }}
)

select
    id as invoice_id,
    customer as stripe_customer_id,
    subscription as subscription_id,
    number as invoice_number,
    status,
    billing_reason,
    collection_method,
    lower(currency) as currency,
    subtotal,
    total,
    amount_due,
    amount_paid,
    make_timestamp(period_start * 1000000) as period_start_at,
    make_timestamp(period_end * 1000000) as period_end_at,
    make_timestamp(created * 1000000) as created_at
from source
