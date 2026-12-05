{{ config(tags=['trips']) }}

-- Network-wide departures for every New York local hour of the history,
-- zero when no trip started.
with departures as (
    select date_trunc('hour', started_at_ny) as hour_start_ny, count(*) as departures
    from {{ ref('int_trips__validated') }}
    where reject_reason is null
    group by all
)

select
    c.hour_start_ny,
    c.date_ny,
    c.iso_weekday,
    c.hour_of_day,
    c.is_weekend,
    coalesce(d.departures, 0) as departures
from {{ ref('int_trips__history_calendar') }} as c
left join departures as d on c.hour_start_ny = d.hour_start_ny
