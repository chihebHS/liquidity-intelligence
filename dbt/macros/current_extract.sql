{#- Keep only the rows of the ERP extract currently in force (see stg_erp__current_extract).
    Raw tables hold every extract ever loaded, each tagged with `_extract_id`. -#}
{% macro current_extract_filter(alias='src') -%}
{{ alias }}._extract_id = (select extract_id from {{ ref('stg_erp__current_extract') }})
{%- endmacro %}
