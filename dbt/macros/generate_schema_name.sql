{#
  Use the layer name (staging, intermediate, marts) as the schema instead of
  dbt's default "<target schema>_<layer>", so tables are raw.*, staging.*,
  intermediate.* and marts.* in the warehouse.
#}
{% macro generate_schema_name(custom_schema_name, node) -%}
    {%- if custom_schema_name is none -%}{{ target.schema }}{%- else -%}{{ custom_schema_name | trim }}{%- endif -%}
{%- endmacro %}
