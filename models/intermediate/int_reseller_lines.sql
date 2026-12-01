-- One row per reseller x period x end customer x product: the three statement layouts unioned,
-- latest statement version only, net of the reseller's margin in the reseller's currency.
with unioned as (
    select * from {{ ref('stg_reseller__fremen') }}
    union all by name
    select * from {{ ref('stg_reseller__guild') }}
    union all by name
    select * from {{ ref('stg_reseller__spacing') }}
)

select
    md5(reseller || '|' || strftime(period_month, '%Y-%m') || '|' || end_customer_name || '|'
        || product_raw) as reseller_line_id,
    reseller,
    reseller_name,
    period_month,
    end_customer_name,
    product,
    tier,
    product_raw,
    quantity,
    currency,
    gross_minor,
    margin_minor,
    net_minor,
    product in ('platform', 'seats') as is_committed,
    statement_version,
    source_file
from unioned
