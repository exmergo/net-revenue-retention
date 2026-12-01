-- One row per design-partner agreement (blank and note rows of the Sheets export dropped). Start
-- dates are parsed by shape; the free period is converted to days (a month counts 30 days). The
-- champion and notes columns are not carried (personal data).
with source as (
    select * from {{ source('raw', 'design_partner_agreements') }}
),

rows as (
    select
        trim("Company") as company_name,
        trim("Start date") as start_raw,
        lower(trim("Free period")) as free_raw,
        lower(trim(coalesce("Converted?", ''))) as converted_raw
    from source
    where nullif(trim("Company"), '') is not null
)

select
    company_name,
    {{ normalize_company_name('company_name') }} as company_name_normalized,
    case
        when regexp_matches(start_raw, '^\d{4}-\d{2}-\d{2}$') then strptime(start_raw, '%Y-%m-%d')
        -- dd/mm/yyyy and dd.mm.yyyy: a first part above 12 occurs, so day first
        when regexp_matches(start_raw, '^\d{2}/\d{2}/\d{4}$') then strptime(start_raw, '%d/%m/%Y')
        when regexp_matches(start_raw, '^\d{2}\.\d{2}\.\d{4}$') then strptime(start_raw, '%d.%m.%Y')
        when regexp_matches(start_raw, '^\d{2}/\d{2}/\d{2}$') then strptime(start_raw, '%m/%d/%y')
        when regexp_matches(start_raw, '^[A-Za-z]+ \d{1,2} \d{4}$') then strptime(start_raw, '%B %d %Y')
    end::date as start_date,
    case
        when regexp_matches(free_raw, '^\d+ days?$')
            then cast(regexp_extract(free_raw, '^(\d+)', 1) as integer)
        when regexp_matches(free_raw, '^\d+ (mo|month|months)$')
            then 30 * cast(regexp_extract(free_raw, '^(\d+)', 1) as integer)
        when regexp_matches(free_raw, '^three (mo|month|months)$') then 90
        when regexp_matches(free_raw, '^six (mo|month|months)$') then 180
    end as free_period_days,
    case
        when converted_raw in ('true', 'y', 'yes', '1') then true
        when converted_raw in ('false', 'n', 'no', '0') then false
    end as converted
from rows
