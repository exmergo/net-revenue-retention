-- One row per HubSpot company record (duplicates included; the spine folds them). The company
-- owner is not carried (personal data; no policy reads it).
with source as (
    select * from {{ source('raw', 'hubspot_companies') }}
),

cleaned as (
    select
        trim("Record ID") as hubspot_company_id,
        "Company name" as company_name,
        {{ normalize_domain('"Company Domain Name"') }} as domain,
        nullif(trim("Parent Company ID"), '') as parent_company_id,
        lower(trim(coalesce("Segment", ''))) as segment_clean,
        "Segment" as segment_raw,
        nullif(trim("Country/Region"), '') as country,
        try_strptime(trim("Create Date"), '%Y-%m-%d %H:%M') as created_at,
        lower(trim("Lifecycle Stage")) as lifecycle_stage
    from source
)

select
    hubspot_company_id,
    company_name,
    {{ normalize_company_name('company_name') }} as company_name_normalized,
    domain,
    parent_company_id,
    case
        when segment_clean = '' then 'Unknown'
        when segment_clean like 'ent%' then 'Enterprise'
        when segment_clean in ('mm', 'mid-market', 'mid market', 'midmarket') then 'Mid-Market'
        when segment_clean in ('smb', 'small business') then 'SMB'
        when segment_clean = 'partner' then 'Partner'
        else 'Unknown'
    end as segment,
    segment_raw,
    country,
    created_at,
    lifecycle_stage
from cleaned
