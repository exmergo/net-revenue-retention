-- Fremen Distribution GmbH statements: one row per period x end customer x product. EUR, German
-- headers, gross plus `Provision %`; net = gross x (100 - Provision %) / 100.
-- From November 2026 (#6) the end customer column is `Kunde` (it was `Endkunde`) and amounts are
-- written `1,234.50` (they were `1.234,50`). Both spellings are read, statement by statement.
with source as (
    select * from {{ source('raw', 'reseller_fremen') }}
),

parsed as (
    select
        strptime('01/' || trim("Abrechnungsmonat"), '%d/%m/%Y')::date as period_month,
        -- whichever of the two names the loaded statements carry (the loader unions by name)
        coalesce(*columns('^(Endkunde|Kunde)$')) as end_customer_name,
        trim("Produkt") as product_raw,
        try_cast(trim("Menge") as bigint) as quantity,
        -- the mark before the last two digits is the decimal mark: ',' in German amounts
        -- (`1.234,50`, '.' groups thousands), '.' in English ones (`1,234.50`, ',' groups)
        cast(
            cast(
                case
                    when trim("Betrag brutto (EUR)") like '%,__'
                        then replace(replace(trim("Betrag brutto (EUR)"), '.', ''), ',', '.')
                    else replace(trim("Betrag brutto (EUR)"), ',', '')
                end as decimal(18, 2)
            ) * 100 as bigint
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
