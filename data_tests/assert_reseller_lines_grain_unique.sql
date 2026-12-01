-- int_reseller_lines is unique on reseller x period x end customer x product, after restatements.
select reseller, period_month, end_customer_name, product_raw, count(*) as row_count
from {{ ref('int_reseller_lines') }}
group by all
having count(*) > 1
