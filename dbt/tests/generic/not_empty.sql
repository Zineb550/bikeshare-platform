{# Fails when the model has no rows: a silently empty mart is a bug. #}
{% test not_empty(model) %}
select 1 as no_rows
from (select count(*) as n from {{ model }})
where n = 0
{% endtest %}
