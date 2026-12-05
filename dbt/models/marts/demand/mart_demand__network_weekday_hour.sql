{{ config(tags=['trips']) }}

-- Typical network demand per ISO weekday and hour of day:
--   avg_departures = network departures in that weekday-hour / number of such
--   weekdays in the history (zero-trip hours count).
select
    iso_weekday,
    hour_of_day,
    count(*) as days_observed,
    avg(departures) as avg_departures
from {{ ref('int_trips__network_hourly') }}
group by iso_weekday, hour_of_day
