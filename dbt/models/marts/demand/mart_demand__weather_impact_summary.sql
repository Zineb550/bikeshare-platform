{{ config(tags=['trips', 'weather']) }}

-- One-line answer to "how much does rain reduce trips?":
--   expected_trips_if_dry = for every rainy hour, the dry-hour average of the same
--                           hour of day and day type, summed
--   rainy_to_dry_ratio    = actual trips in rainy hours / expected_trips_if_dry
with rainy_hours as (
    select n.hour_of_day, n.is_weekend, n.departures
    from {{ ref('int_trips__network_hourly') }} as n
    join {{ ref('int_weather__hourly_classes') }} as w on n.hour_start_ny = w.hour_start_ny
    where w.weather_class = 'rainy'
),

dry_baseline as (
    select hour_of_day, day_type = 'weekend' as is_weekend, avg_trips_dry
    from {{ ref('mart_demand__weather_impact') }}
)

select
    count(*) as rainy_hours,
    sum(r.departures) as trips_in_rainy_hours,
    sum(b.avg_trips_dry) as expected_trips_if_dry,
    sum(r.departures) / nullif(sum(b.avg_trips_dry), 0) as rainy_to_dry_ratio,
    {{ var('rainy_hour_min_precip_mm') }} as rainy_hour_min_precip_mm,
    {{ var('dry_hour_max_precip_mm') }} as dry_hour_max_precip_mm
from rainy_hours as r
join dry_baseline as b on r.hour_of_day = b.hour_of_day and r.is_weekend = b.is_weekend
