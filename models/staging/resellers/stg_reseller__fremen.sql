-- Fremen Distribution GmbH statements: one row per period x end customer x product. EUR, German
-- headers, `1.234,50` amounts, gross plus `Provision %`; net = gross x (100 - Provision %) / 100.
with source as (
    select * from {{ source('raw', 'reseller_fremen') }}
),

parsed as (
    select
        strptime('01/' || trim("Abrechnungsmonat"), '%d/%m/%Y')::date as period_month,
        "Endkunde" as end_customer_name,
        trim("Produkt") as product_raw,
        try_cast(trim("Menge") as bigint) as quantity,
        -- German locale: '.' groups thousands, ',' is the decimal mark
        cast(
            cast(replace(replace(trim("Betrag brutto (EUR)"), '.', ''), ',', '.') as decimal(18, 2))
            * 100 as bigint
        ) as gross_minor,
        cast(trim("Provision %") as integer) as margin_pct,
        _source_file as source_file
    from source
)

select
    'fremen' as reseller,
    'Fremen Distribution GmbH' as reseller_name,
    period_month,
    end_customer_name,
    product_raw,
    case
        when product_raw like 'Plattform %' then 'platform'
        when product_raw = 'Arbeitsplätze' then 'seats'
        when product_raw = 'Agenten-Credits' then 'credits'
    end as product,
    lower(nullif(regexp_extract(product_raw, '^Plattform (.+)$', 1), '')) as tier,
    quantity,
    'eur' as currency,
    gross_minor,
    gross_minor - (gross_minor * (100 - margin_pct)) // 100 as margin_minor,
    (gross_minor * (100 - margin_pct)) // 100 as net_minor,
    1 as statement_version,
    source_file
from parsed
