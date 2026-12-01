-- Standing Violation: reseller end-customer names that match no parent by name or by the reviewed
-- seed, and go to the placeholder parent UNMAPPED-<RESELLER>. The measured baseline is 4 names
-- (Scope Report #3): the build warns with the count while it holds, and fails when it grows.
-- Map a name in seeds/account_overrides.csv (source reseller_customer) to clear it.
{{ config(severity='error', warn_if='>0', error_if='>4') }}

select
    name_map.reseller,
    name_map.end_customer_name_normalized,
    count(lines.reseller_line_id) as statement_lines
from {{ ref('int_reseller_customer_map') }} as name_map
join {{ ref('int_reseller_lines') }} as lines using (reseller, end_customer_name)
where name_map.resolved_by = 'placeholder'
group by all
