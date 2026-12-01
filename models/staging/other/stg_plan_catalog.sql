-- One row per price in the reviewed catalogue (seeds/plan_catalog.csv): the prices CHOAM AI
-- sells, with tier, component and the included and overage credit terms. Read by the coverage
-- contract on stg_stripe__subscription_items.price_id (#6): every price sold is catalogued.
with catalogue as (
    select * from {{ ref('plan_catalog') }}
)

select
    price_id,
    tier,
    component,
    billing_interval,
    currency,
    unit_amount,
    included_credits_per_month,
    overage_per_1k_credits
from catalogue
