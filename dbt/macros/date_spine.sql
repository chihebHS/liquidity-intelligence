{#- Contiguous days between two date expressions (inclusive), as column `date_day`.
    T-SQL, no package needed: row numbers over a cross join of system catalog rows. -#}
{% macro date_spine(start_expr, end_expr) -%}
select dateadd(day, n.i, {{ start_expr }}) as date_day
from (
    select top (datediff(day, {{ start_expr }}, {{ end_expr }}) + 1)
        cast(row_number() over (order by (select null)) - 1 as int) as i
    from sys.all_objects as a
    cross join sys.all_objects as b
) as n
{%- endmacro %}
