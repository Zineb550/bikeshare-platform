{# Render a dbt var list as a SQL list of literals: ['a', 'b'] -> ('a', 'b'). #}
{% macro sql_list(values) -%}
    ({%- for v in values -%}{%- if v is string -%}'{{ v }}'{%- else -%}{{ v }}{%- endif -%}{%- if not loop.last -%}, {% endif -%}{%- endfor -%})
{%- endmacro %}
