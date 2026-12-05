{{ config(tags=['trips', 'weather']) }}

-- Network trips per hour in dry versus rainy hours, compared within the same
-- hour of day and day type (weekday / weekend) so that rain at 3 a.m. is not
-- compared with dry rush hours.
--   avg_trips_dry   = mean departures over dry hours of that cell
--   avg_trips_rainy = mean departures over rainy hours of that cell
--   rainy_to_dry_ratio = avg_trips_rainy / avg_trips_dry
-- Rainy / dry thresholds: vars rainy_hour_min_precip_mm, dry_hour_max_precip_mm.
with hours as (
    select n.hour_of_day, n.is_weekend, n.departures, w.weather_class
    from {{ ref('int_trips__network_hourly') }} as n
    join {{ ref('int_weather__hourly_classes') }} as w on n.hour_start_ny = w.hour_start_ny
)

select
    hour_of_day,
    case when is_weekend then 'weekend' else 'weekday' end as day_type,
    count(*) filter (where weather_class = 'dry') as dry_hours,
    count(*) filter (where weather_class = 'rainy') as rainy_hours,
    avg(departures) filter (where weather_class = 'dry') as avg_trips_dry,
    avg(departures) filter (where weather_class = 'rainy') as avg_trips_rainy,
    avg(departures) filter (where weather_class = 'rainy')
        / nullif(avg(departures) filter (where weather_class = 'dry'), 0) as rainy_to_dry_ratio
from hours
group by all
