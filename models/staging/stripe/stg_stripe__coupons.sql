-- One row per coupon. The coupon name is not carried (Dex flags it; no policy reads it).
with source as (
    select * from {{ source('raw', 'stripe_coupons') }}
)

select
    id as coupon_id,
    percent_off,
    duration,
    duration_in_months,
    valid as is_valid,
    make_timestamp(created * 1000000) as created_at
from source
