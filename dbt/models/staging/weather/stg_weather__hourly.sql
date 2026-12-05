{{ config(tags=['weather']) }}

-- One value per New York local hour, combining both Open-Meteo sources:
--  * each source: the most recent fetch of that hour wins;
--  * archive hours are kept only if the hour had ended when the archive was
--    fetched (later archive hours are model output, not reanalysis);
--  * when both sources cover an hour, archive wins over forecast.
with typed as (
    select
        source,
        strptime(time_local, '%Y-%m-%dT%H:%M') as hour_start_ny,
        temperature_2m as temperature_c,
        precipitation as precipitation_mm,
        rain as rain_mm,
        snowfall as snowfall_cm,
        wind_speed_10m as wind_speed_kmh,
        weather_code,
        fetched_at_utc,
        (fetched_at_utc at time zone 'UTC') at time zone 'America/New_York' as fetched_at_ny,
        loaded_at
    from {{ source('raw', 'weather_hourly') }}
    where precipitation is not null
),

eligible as (
    select *
    from typed
    where source = 'forecast'
       or hour_start_ny + interval 1 hour <= fetched_at_ny
),

latest_per_source as (
    select *
    from eligible
    qualify row_number() over (partition by source, hour_start_ny order by fetched_at_utc desc, loaded_at desc) = 1
)

select
    hour_start_ny,
    temperature_c,
    precipitation_mm,
    rain_mm,
    snowfall_cm,
    wind_speed_kmh,
    weather_code,
    source as weather_source,
    -- a forecast value for an hour that had not started when it was fetched
    (source = 'forecast' and hour_start_ny > fetched_at_ny) as is_forecast,
    fetched_at_utc
from latest_per_source
qualify row_number() over (partition by hour_start_ny order by (source = 'archive') desc) = 1
