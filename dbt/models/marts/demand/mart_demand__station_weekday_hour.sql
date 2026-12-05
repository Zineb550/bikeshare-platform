{{ config(tags=['trips']) }}

-- Typical demand per station, ISO weekday (1 = Monday) and hour of day:
--   avg_departures = departures in that weekday-hour / number of such weekdays
--                    since the station's first trip (zero-trip hours count)
--   avg_arrivals   = same for arrivals
--   avg_net_flow   = avg_arrivals - avg_departures (positive: station fills up)
select
    e.station_key,
    s.station_name,
    s.latitude,
    s.longitude,
    e.iso_weekday,
    e.hour_of_day,
    e.days_observed,
    e.avg_departures,
    e.avg_arrivals,
    e.avg_net_flow
from {{ ref('int_demand__station_weekday_hour') }} as e
join {{ ref('int_trips__station_lookup') }} as s on e.station_key = s.station_key
