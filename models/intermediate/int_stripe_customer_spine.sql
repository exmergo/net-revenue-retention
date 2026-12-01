-- One row per non-test Stripe customer, resolved to its canonical HubSpot company and parent
-- account by the locked spine order, recording which rule resolved it:
--   1 `metadata`: the first of metadata.hubspot_id, hs_company, crm_id whose digits are a Record ID
--   2 `email_domain`: the email domain equals exactly one normalized HubSpot domain
--   3 `override`: a reviewed `stripe_customer` row of account_overrides
-- Test and internal customers are not in the spine, so no governed model can reach them.
with customers as (
    select * from {{ ref('stg_stripe__customers') }}
    where not is_test
),

companies as (
    select * from {{ ref('int_hubspot_canonical_company') }}
),

metadata_keys as (
    select stripe_customer_id, 1 as key_order, metadata_hubspot_id as company_key from customers
    union all
    select stripe_customer_id, 2, metadata_hs_company from customers
    union all
    select stripe_customer_id, 3, metadata_crm_id from customers
),

by_metadata as (
    select metadata_keys.stripe_customer_id,
           arg_min(companies.hubspot_company_id, metadata_keys.key_order) as hubspot_company_id
    from metadata_keys
    join companies on companies.hubspot_company_id = metadata_keys.company_key
    group by metadata_keys.stripe_customer_id
),

unique_domains as (
    select domain, any_value(hubspot_company_id) as hubspot_company_id
    from companies
    where domain is not null
    group by domain
    having count(*) = 1
),

by_domain as (
    select customers.stripe_customer_id, unique_domains.hubspot_company_id
    from customers
    join unique_domains on unique_domains.domain = customers.email_domain
),

by_override as (
    select source_key as stripe_customer_id, hubspot_company_id
    from {{ ref('account_overrides') }}
    where source = 'stripe_customer'
),

resolved as (
    select
        customers.stripe_customer_id,
        customers.currency,
        case
            when by_metadata.hubspot_company_id is not null then 'metadata'
            when by_domain.hubspot_company_id is not null then 'email_domain'
            when by_override.hubspot_company_id is not null then 'override'
        end as resolved_by,
        coalesce(
            by_metadata.hubspot_company_id,
            by_domain.hubspot_company_id,
            by_override.hubspot_company_id
        ) as matched_company_id
    from customers
    left join by_metadata using (stripe_customer_id)
    left join by_domain using (stripe_customer_id)
    left join by_override using (stripe_customer_id)
)

select
    resolved.stripe_customer_id,
    resolved.currency,
    resolved.resolved_by,
    resolved.matched_company_id,
    companies.canonical_company_id as hubspot_company_id,
    companies.parent_account_id
from resolved
left join companies on companies.hubspot_company_id = resolved.matched_company_id
