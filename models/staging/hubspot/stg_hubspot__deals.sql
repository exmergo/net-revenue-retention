-- One row per HubSpot deal. A cross-check only: no ARR policy reads deal amounts. The deal owner
-- is not carried (personal data).
with source as (
    select * from {{ source('raw', 'hubspot_deals') }}
),

cleaned as (
    select
        *,
        lower(trim(coalesce("Is design partner", ''))) as dp_flag,
        lower(trim(coalesce("Pilot", ''))) as pilot_flag,
        lower(trim(coalesce("Reseller", ''))) as reseller_flag
    from source
)

select
    trim("Record ID") as deal_id,
    "Deal Name" as deal_name,
    nullif(trim("Associated Company IDs"), '') as hubspot_company_id,
    try_cast(replace(trim("Amount"), ',', '') as decimal(18, 2)) as amount,
    coalesce(
        try_strptime(trim("Close Date"), '%m/%d/%Y'),
        try_strptime(trim("Close Date"), '%Y-%m-%d')
    )::date as close_date,
    lower(trim("Deal Stage")) as deal_stage,
    lower(trim("Pipeline")) as pipeline,
    dp_flag in ('true', '1', 'yes', 'y') as is_design_partner,
    pilot_flag in ('true', '1', 'yes', 'y', 'pilot') as is_pilot,
    case
        when reseller_flag like 'fremen%' then 'fremen'
        when reseller_flag like 'guild%' then 'guild'
        when reseller_flag like 'spacing%' then 'spacing'
    end as reseller,
    coalesce(
        try_strptime(trim("Contract start date"), '%Y-%m-%d'),
        try_strptime(trim("Contract start date"), '%m/%d/%Y')
    )::date as contract_start_date,
    coalesce(
        try_strptime(trim("Contract end date"), '%Y-%m-%d'),
        try_strptime(trim("Contract end date"), '%m/%d/%Y')
    )::date as contract_end_date
from cleaned
