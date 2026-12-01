-- One row per subscription item (a price on a subscription for a span of time; a quantity or
-- tier change ends one item and starts another).
with source as (
    select * from {{ source('raw', 'stripe_subscription_items') }}
)

select
    id as subscription_item_id,
    subscription as subscription_id,
    price as price_id,
    quantity,
    make_timestamp(created * 1000000) as created_at,
    make_timestamp(ended_at * 1000000) as ended_at
from source
