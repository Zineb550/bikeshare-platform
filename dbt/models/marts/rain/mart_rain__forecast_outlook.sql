{{ config(tags=['live', 'weather']) }}

-- Weather for the current New York hour and the next var rain_alert_horizon_hours
-- hours, with the rain onset flag. "Now" is the time of the latest GBFS snapshot.
with as_of as (
    select max(snapshot_at_ny) as as_of_ny from {{ ref('fct_station_status') }}
)

select
    w.hour_start_ny,
    w.precipitation_mm,
    w.rain_mm,
    w.snowfall_cm,
    w.temperature_c,
    w.weather_code,
    w.weather_class,
    w.is_rain_onset,
    w.is_forecast,
    w.weather_source,
    a.as_of_ny
from {{ ref('int_weather__hourly_classes') }} as w
cross join as_of as a
where w.hour_start_ny >= date_trunc('hour', a.as_of_ny)
  and w.hour_start_ny <= a.as_of_ny + interval {{ var('rain_alert_horizon_hours') }} hour
