{#- Use the folder's +schema as-is (staging, intermediate, marts, seeds) instead of dbt's default
    "<target_schema>_<custom>", so relation names stay what the CLI, checks, report and Dives
    query (D24). -#}
{% macro generate_schema_name(custom_schema_name, node) -%}
    {%- if custom_schema_name is none -%}{{ target.schema }}{%- else -%}{{ custom_schema_name | trim }}{%- endif -%}
{%- endmacro %}
