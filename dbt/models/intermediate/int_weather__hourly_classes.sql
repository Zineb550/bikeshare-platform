{{ config(tags=['weather']) }}

-- Weather hours classified for the rain analyses:
--   rainy: precipitation >= var rainy_hour_min_precip_mm
--   dry:   precipitation <= var dry_hour_max_precip_mm
--   light: in between (left out of rainy-vs-dry comparisons)
-- A rain onset is a rainy hour whose previous hour is dry; the pre-onset hour is
-- the dry hour just before it.
with classified as (
    select
        *,
        case
            when precipitation_mm >= {{ var('rainy_hour_min_precip_mm') }} then 'rainy'
            when precipitation_mm <= {{ var('dry_hour_max_precip_mm') }} then 'dry'
            else 'light'
        end as weather_class
    from {{ ref('stg_weather__hourly') }}
)

select
    *,
    weather_class = 'rainy'
        and lag(weather_class) over (order by hour_start_ny) = 'dry'
        and lag(hour_start_ny) over (order by hour_start_ny) = hour_start_ny - interval 1 hour
        as is_rain_onset,
    weather_class = 'dry'
        and lead(weather_class) over (order by hour_start_ny) = 'rainy'
        and lead(hour_start_ny) over (order by hour_start_ny) = hour_start_ny + interval 1 hour
        as is_pre_onset
from classified
