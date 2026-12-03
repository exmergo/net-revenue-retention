-- One row per HubSpot company record. A `hubspot_company` override folds a duplicate record into
-- its canonical company (following chains of folds); the parent account is the top of the
-- canonical `Parent Company ID` chain, each step canonicalized again. The chain stops at a
-- company finance reviewed as acquired (seeds/reviewed_acquisitions.csv, #19): it is its own
-- parent account, and int_parent_acquisitions rolls it into its acquirer 12 months after the
-- acquisition. An unreviewed re-parent is followed, as the locked spine rule says.
with recursive

companies as (
    select * from {{ ref('stg_hubspot__companies') }}
),

acquired as (
    select hubspot_company_id from {{ ref('reviewed_acquisitions') }}
),

folds as (
    select source_key as hubspot_company_id, hubspot_company_id as folded_into
    from {{ ref('account_overrides') }}
    where source = 'hubspot_company'
),

fold_walk(start_id, current_id, depth) as (
    select hubspot_company_id, hubspot_company_id, 0 from companies
    union all
    select fold_walk.start_id, folds.folded_into, fold_walk.depth + 1
    from fold_walk
    join folds on folds.hubspot_company_id = fold_walk.current_id
    where fold_walk.depth < 20
),

canonical as (
    select start_id as hubspot_company_id, arg_max(current_id, depth) as canonical_company_id
    from fold_walk
    group by start_id
),

parent_walk(start_id, current_id, depth) as (
    select hubspot_company_id, canonical_company_id, 0 from canonical
    union all
    select parent_walk.start_id, up.canonical_company_id, parent_walk.depth + 1
    from parent_walk
    join companies on companies.hubspot_company_id = parent_walk.current_id
    join canonical as up on up.hubspot_company_id = companies.parent_company_id
    left join acquired on acquired.hubspot_company_id = parent_walk.current_id
    where parent_walk.depth < 20
        and acquired.hubspot_company_id is null
),

parents as (
    select
        start_id as hubspot_company_id,
        arg_max(current_id, depth) as parent_account_id,
        max(depth) as chain_depth
    from parent_walk
    group by start_id
)

select
    companies.hubspot_company_id,
    companies.company_name,
    companies.company_name_normalized,
    companies.domain,
    companies.parent_company_id,
    companies.segment,
    companies.country,
    companies.lifecycle_stage,
    canonical.canonical_company_id,
    canonical.canonical_company_id <> companies.hubspot_company_id as is_folded_duplicate,
    parents.parent_account_id,
    parents.chain_depth
from companies
join canonical using (hubspot_company_id)
join parents using (hubspot_company_id)
