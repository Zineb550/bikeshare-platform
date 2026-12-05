{{ config(tags=['live']) }}

-- Freshness of each source at build time (age = build time - newest data).
-- max_expected_age_minutes is the age above which the source is late; the trip
-- history is a monthly batch, so it has no live threshold.
with sources as (
    select 'gbfs_station_status' as source, max(snapshot_at_utc) as latest_data_at_utc,
           {{ var('gbfs_max_staleness_minutes') }} as max_expected_age_minutes,
           'feed last_updated of the newest snapshot' as measured_on
    from {{ ref('stg_gbfs__station_status') }}
    union all
    select 'gbfs_station_information', max(info_updated_at_utc), 90,
           'feed last_updated of the newest station_information file'
    from {{ ref('stg_gbfs__station_information') }}
    union all
    select 'weather_forecast', max(fetched_at_utc), 120, 'time of the newest forecast fetch'
    from {{ source('raw', 'weather_hourly') }}
    where source = 'forecast'
    union all
    select 'weather_archive', max(fetched_at_utc), 120, 'time of the newest archive fetch'
    from {{ source('raw', 'weather_hourly') }}
    where source = 'archive'
    union all
    select 'trips_history', max(started_at_ny at time zone 'America/New_York') at time zone 'UTC', null,
           'start of the newest valid trip (monthly batch, history ends with the last published month)'
    from {{ ref('fct_trips') }}
)

select
    source,
    latest_data_at_utc,
    (latest_data_at_utc at time zone 'UTC') at time zone 'America/New_York' as latest_data_at_ny,
    date_diff('second', latest_data_at_utc, now() at time zone 'UTC') / 60.0 as age_minutes,
    max_expected_age_minutes,
    max_expected_age_minutes is not null
        and (latest_data_at_utc is null
             or date_diff('second', latest_data_at_utc, now() at time zone 'UTC') / 60.0 > max_expected_age_minutes)
        as is_late,
    measured_on,
    now() at time zone 'UTC' as checked_at_utc
from sources
