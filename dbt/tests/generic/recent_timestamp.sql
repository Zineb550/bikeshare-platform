{#
  Freshness check: fails when the newest value of a UTC timestamp column is
  older than `max_minutes` compared to the wall clock (or when the table is
  empty). Used on GBFS snapshots so a stopped collector fails the build.
  CI runs on frozen fixtures and sets the threshold through a var.
#}
{% test recent_timestamp(model, column_name, max_minutes) %}
select max({{ column_name }}) as newest_value,
       (now() at time zone 'UTC') as checked_at_utc
from {{ model }}
having max({{ column_name }}) is null
    or max({{ column_name }}) < (now() at time zone 'UTC') - to_minutes(cast({{ max_minutes }} as bigint))
{% endtest %}
