{{ config(tags=['trips']) }}

-- Average departures and arrivals per station, ISO weekday and hour of day.
-- The average divides by every day of that weekday between the station's first
-- trip and the end of the history, so hours with no trip count as zero and a
-- station opened in June is not diluted by the months before it existed.
with station_span as (
    select station_key, min(cast(hour_start_ny as date)) as first_day
    from {{ ref('int_trips__station_hourly') }}
    group by station_key
),

days_per_weekday as (
    select s.station_key, c.iso_weekday, count(distinct c.date_ny) as days_observed
    from station_span as s
    join {{ ref('int_trips__history_calendar') }} as c on c.date_ny >= s.first_day
    group by all
),

totals as (
    select station_key, isodow(hour_start_ny) as iso_weekday, hour(hour_start_ny) as hour_of_day,
           sum(departures) as departures, sum(arrivals) as arrivals
    from {{ ref('int_trips__station_hourly') }}
    group by all
),

grid as (
    select d.station_key, d.iso_weekday, h.hour_of_day, d.days_observed
    from days_per_weekday as d
    cross join range(24) as h(hour_of_day)
)

select
    g.station_key,
    g.iso_weekday,
    g.hour_of_day,
    g.days_observed,
    coalesce(t.departures, 0) as total_departures,
    coalesce(t.arrivals, 0) as total_arrivals,
    coalesce(t.departures, 0) / g.days_observed as avg_departures,
    coalesce(t.arrivals, 0) / g.days_observed as avg_arrivals,
    (coalesce(t.arrivals, 0) - coalesce(t.departures, 0)) / g.days_observed as avg_net_flow
from grid as g
left join totals as t
    on g.station_key = t.station_key and g.iso_weekday = t.iso_weekday and g.hour_of_day = t.hour_of_day
