{# lowercase; strip http(s)://, www. and any path. Empty -> NULL. #}
{% macro normalize_domain(column) -%}
nullif(trim(split_part(
    regexp_replace(regexp_replace(lower(trim({{ column }})), '^https?://', ''), '^www\.', ''),
    '/', 1)), '')
{%- endmacro %}
