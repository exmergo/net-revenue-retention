-- One row per Stripe price. Amounts in minor units of the price's currency.
with source as (
    select * from {{ source('raw', 'stripe_prices') }}
)

select
    id as price_id,
    product as product_id,
    nickname as price_nickname,
    lower(currency) as currency,
    unit_amount,
    type as price_type,
    recurring."interval" as billing_interval,
    recurring.usage_type as usage_type,
    active as is_active,
    make_timestamp(created * 1000000) as created_at
from source
