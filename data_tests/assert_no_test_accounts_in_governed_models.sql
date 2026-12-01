-- No test or internal Stripe customer reaches a governed model.
with governed_customers as (
    select stripe_customer_id, 'int_stripe_customer_spine' as model
    from {{ ref('int_stripe_customer_spine') }}
    union all
    select stripe_customer_id, 'int_stripe_workspace_map'
    from {{ ref('int_stripe_workspace_map') }}
    union all
    select stripe_customer_id, 'int_revenue_lines'
    from {{ ref('int_revenue_lines') }}
    where stripe_customer_id is not null
)

select governed_customers.model, count(*) as test_customers
from governed_customers
join {{ ref('stg_stripe__customers') }} as customers using (stripe_customer_id)
where customers.is_test
group by all
