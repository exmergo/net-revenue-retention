-- Every non-test Stripe customer resolves to exactly one parent account (measured in #3: 0 left).
-- Uniqueness of the spine's grain is its own test; this one finds customers missing from the
-- spine or resolved to no parent.
select customers.stripe_customer_id
from {{ ref('stg_stripe__customers') }} as customers
left join {{ ref('int_stripe_customer_spine') }} as spine using (stripe_customer_id)
where not customers.is_test
    and spine.parent_account_id is null
