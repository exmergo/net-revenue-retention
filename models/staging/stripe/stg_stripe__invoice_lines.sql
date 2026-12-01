-- One row per invoice line, with its `kind`: a subscription line, a metered overage line (a
-- one-time price billed in arrears), or a sales-led manual line (no subscription, no price).
-- Invoice lines are not revenue lines: committed ARR comes from subscription state.
with source as (
    select * from {{ source('raw', 'stripe_invoice_lines') }}
)

select
    id as invoice_line_id,
    invoice as invoice_id,
    subscription as subscription_id,
    subscription_item as subscription_item_id,
    price as price_id,
    case
        when subscription is not null then 'subscription'
        when price is not null then 'metered_overage'
        else 'manual'
    end as kind,
    type as line_type,
    cast(amount as bigint) as amount,
    cast(coalesce(list_sum(list_transform(discount_amounts, lambda d: d.amount)), 0) as bigint)
        as discount_amount,
    lower(currency) as currency,
    quantity,
    proration as is_proration,
    make_timestamp(period.start * 1000000) as period_start_at,
    make_timestamp(period."end" * 1000000) as period_end_at
from source
