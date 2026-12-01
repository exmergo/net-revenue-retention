{# The documented company-name rule (docs/requests/001-raw-sources.md): lowercase; '&' -> 'and';
   every run of characters outside [a-z0-9] -> one space; fold 'b v' -> 'bv'; drop trailing legal
   tokens. Mirrors choam_nrr.generator.names.normalize_company_name. #}
{% macro normalize_company_name(column) -%}
trim(regexp_replace(
    ' ' || regexp_replace(
        trim(regexp_replace(replace(lower({{ column }}), '&', ' and '), '[^a-z0-9]+', ' ', 'g')),
        '\bb v\b', 'bv', 'g'),
    '( (inc|incorporated|ltd|limited|llc|gmbh|ag|corp|corporation|co|plc|sa|sas|bv))+$', ''))
{%- endmacro %}
