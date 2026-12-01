-- Guild Navigators Ltd statements: one row per period x end customer x product. GBP, `Oct 2025`
-- periods, gross plus margin with thousands separators; net = gross - margin.
with source as (
    select * from {{ source('raw', 'reseller_guild') }}
),

parsed as (
    select
        strptime(trim("Statement Period"), '%b %Y')::date as period_month,
        "Customer" as end_customer_name,
        trim("Product") as product_raw,
        try_cast(trim("Units") as bigint) as quantity,
        cast(cast(replace(trim("Gross (GBP)"), ',', '') as decimal(18, 2)) * 100 as bigint)
            as gross_minor,
        cast(cast(replace(trim("Margin (GBP)"), ',', '') as decimal(18, 2)) * 100 as bigint)
            as margin_minor,
        _source_file as source_file
    from source
)

select
    'guild' as reseller,
    'Guild Navigators Ltd' as reseller_name,
    period_month,
    end_customer_name,
    product_raw,
    case
        when product_raw like 'Platform fee - %' then 'platform'
        when product_raw = 'Seats' then 'seats'
        when product_raw = 'Agent compute credits' then 'credits'
    end as product,
    lower(nullif(regexp_extract(product_raw, '^Platform fee - (.+)$', 1), '')) as tier,
    quantity,
    'gbp' as currency,
    gross_minor,
    margin_minor,
    gross_minor - margin_minor as net_minor,
    1 as statement_version,
    source_file
from parsed
