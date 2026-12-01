-- One row per Stripe subscription. Stripe instants are UTC epoch seconds; make_timestamp() turns
-- them into naive UTC timestamps whatever the session time zone. The coupon is the nested discount.
with source as (
    select * from {{ source('raw', 'stripe_subscriptions') }}
)

select
    id as subscription_id,
    customer as stripe_customer_id,
    lower(currency) as currency,
    status,
    collection_method,
    make_timestamp(created * 1000000) as created_at,
    make_timestamp(start_date * 1000000) as started_at,
    make_timestamp(ended_at * 1000000) as ended_at,
    make_timestamp(canceled_at * 1000000) as canceled_at,
    cancellation_details.reason as cancellation_reason,
    make_timestamp(trial_start * 1000000) as trial_start_at,
    make_timestamp(trial_end * 1000000) as trial_end_at,
    trial_start is not null as had_trial,
    discount.coupon.id as coupon_id,
    discount.coupon.percent_off as coupon_percent_off,
    make_timestamp(discount.start * 1000000) as discount_start_at,
    make_timestamp(discount."end" * 1000000) as discount_end_at
from source
