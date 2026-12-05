{{ config(tags=['trips']) }}

-- Valid trips only (reject_reason is null in int_trips__validated), with
-- calendar attributes used by every demand analysis. Times are New York local.
select
    ride_id,
    rideable_type,
    member_casual,
    started_at_ny,
    ended_at_ny,
    cast(started_at_ny as date) as start_date_ny,
    date_trunc('hour', started_at_ny) as start_hour_ny,
    hour(started_at_ny) as start_hour_of_day,
    isodow(started_at_ny) as start_iso_weekday,
    isodow(started_at_ny) >= 6 as is_weekend,
    strftime(started_at_ny, '%Y-%m') as start_month,
    duration_seconds,
    duration_seconds / 60.0 as duration_minutes,
    start_station_id,
    end_station_id,
    start_station_key,
    end_station_key,
    start_station_key = end_station_key as is_round_trip,
    source_month
from {{ ref('int_trips__validated') }}
where reject_reason is null
