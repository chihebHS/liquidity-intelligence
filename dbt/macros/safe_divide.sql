{% macro safe_divide(numerator, denominator) -%}
    case when {{ denominator }} = 0 or {{ denominator }} is null then null
         else cast({{ numerator }} as decimal(28, 6)) / {{ denominator }} end
{%- endmacro %}
