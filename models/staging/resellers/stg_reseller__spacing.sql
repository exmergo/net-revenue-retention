-- Spacing Partners Inc statements: one row per period x end customer x product, latest
-- `statement_version` only (a restatement replaces the whole period). USD, net only.
with source as (
    select * from {{ source('raw', 'reseller_spacing') }}
),

parsed as (
    select
        strptime(trim(period) || '-01', '%Y-%m-%d')::date as period_month,
        end_customer as end_customer_name,
        trim(sku) as product_raw,
        try_cast(trim(qty) as bigint) as quantity,
        cast(cast(trim(net_usd) as decimal(18, 2)) * 100 as bigint) as net_minor,
        cast(trim(statement_version) as integer) as statement_version,
        _source_file as source_file
    from source
),

latest as (
    select *
    from parsed
    qualify statement_version = max(statement_version) over (partition by period_month)
)

select
    'spacing' as reseller,
    'Spacing Partners Inc' as reseller_name,
    period_month,
    end_customer_name,
    product_raw,
    case
        when product_raw like 'PLT-%' then 'platform'
        when product_raw like 'SEAT-%' then 'seats'
        when product_raw = 'CRD' then 'credits'
    end as product,
    lower(nullif(regexp_extract(product_raw, '^(?:PLT|SEAT)-(.+)$', 1), '')) as tier,
    quantity,
    'usd' as currency,
    cast(null as bigint) as gross_minor,
    cast(null as bigint) as margin_minor,
    net_minor,
    statement_version,
    source_file
from latest
