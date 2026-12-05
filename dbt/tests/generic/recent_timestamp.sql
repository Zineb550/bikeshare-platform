{#
  Freshness check: fails when the newest value of a UTC timestamp column is
  older than `max_minutes` compared to the wall clock (or when no row matches).
  `where` optionally restricts the rows checked. Attached to a leaf model so a
  stale source fails the build loudly without skipping the models below it.
  CI runs on frozen fixtures and raises the threshold through a var.
#}
{% test recent_timestamp(model, column_name, max_minutes, where=none) %}
select max({{ column_name }}) as newest_value,
       (now() at time zone 'UTC') as checked_at_utc
from {{ model }}
{% if where %}where {{ where }}{% endif %}
having max({{ column_name }}) is null
    or max({{ column_name }}) < (now() at time zone 'UTC') - to_minutes(cast({{ max_minutes }} as bigint))
{% endtest %}
