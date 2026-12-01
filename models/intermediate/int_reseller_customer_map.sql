-- One row per reseller x raw end-customer name, resolved to a parent account:
--   `name`: the normalized name matches companies (lifecycle other than partner) of exactly one parent
--   `override`: a reviewed `reseller_customer` row keyed `<reseller>|<raw name>`
--   `placeholder`: neither; the line goes to UNMAPPED-<RESELLER>, counted and reported
with names as (
    select distinct reseller, reseller_name, end_customer_name,
           {{ normalize_company_name('end_customer_name') }} as end_customer_name_normalized
    from {{ ref('int_reseller_lines') }}
),

companies as (
    select * from {{ ref('int_hubspot_canonical_company') }}
),

by_name as (
    select company_name_normalized, any_value(parent_account_id) as parent_account_id
    from companies
    where lifecycle_stage <> 'partner'
    group by company_name_normalized
    having count(distinct parent_account_id) = 1
),

by_override as (
    select overrides.source_key, companies.parent_account_id
    from {{ ref('account_overrides') }} as overrides
    join companies on companies.hubspot_company_id = overrides.hubspot_company_id
    where overrides.source = 'reseller_customer'
)

select
    names.reseller,
    names.reseller_name,
    names.end_customer_name,
    names.end_customer_name_normalized,
    case
        when by_name.parent_account_id is not null then 'name'
        when by_override.parent_account_id is not null then 'override'
        else 'placeholder'
    end as resolved_by,
    coalesce(
        by_name.parent_account_id,
        by_override.parent_account_id,
        'UNMAPPED-' || upper(names.reseller)
    ) as parent_account_id
from names
left join by_name on by_name.company_name_normalized = names.end_customer_name_normalized
left join by_override on by_override.source_key = names.reseller || '|' || names.end_customer_name
