-- Every parent account traces back to a source: at least one Stripe customer or one reseller
-- end-customer name.
select parent_account_id
from {{ ref('dim_parent_account') }}
where stripe_customers + reseller_end_customer_names = 0
