{{ config(tags=['trips']) }}

-- Every trip row with the reason it is rejected (null = valid) and the station
-- keys of both ends. Reasons are checked in this order, first match wins:
--   bad_timestamp       start or end not parseable, or start outside the file's
--                       month by more than one day
--   outside_history     start before the first or after the last loaded month
--                       (e.g. trips from 31 December in the January file), so
--                       every day of the history window is complete
--   invalid_value       missing ride_id, unknown rideable_type or member_casual
--   duplicate           ride_id already seen in an earlier row
--   no_station          start or end station missing (e-bike left outside a dock)
--   outside_nyc         start or end station in Jersey City or Hoboken
--   impossible_duration shorter than var min_trip_seconds or longer than
--                       var max_trip_hours (includes negative durations)
with trips as (
    select
        t.*,
        strptime(t.source_month || '-01', '%Y-%m-%d') as month_start
    from {{ ref('stg_trips__trips') }} as t
),

history_window as (
    select
        min(strptime(source_month || '-01', '%Y-%m-%d')) as history_start,
        max(strptime(source_month || '-01', '%Y-%m-%d')) + interval 1 month as history_end
    from {{ ref('stg_trips__trips') }}
),

matches as (
    select trip_station_id, station_key, is_outside_nyc
    from {{ ref('int_trips__station_match') }}
)

select
    t.ride_id,
    t.rideable_type,
    t.member_casual,
    t.started_at_ny,
    t.ended_at_ny,
    t.duration_seconds,
    t.start_station_id,
    t.end_station_id,
    s.station_key as start_station_key,
    e.station_key as end_station_key,
    t.source_month,
    case
        when t.started_at_ny is null or t.ended_at_ny is null
          or t.started_at_ny < t.month_start - interval 1 day
          or t.started_at_ny >= t.month_start + interval 1 month + interval 1 day
            then 'bad_timestamp'
        when t.started_at_ny < w.history_start or t.started_at_ny >= w.history_end then 'outside_history'
        when t.ride_id is null
          or t.rideable_type not in ('classic_bike', 'electric_bike')
          or t.member_casual not in ('member', 'casual')
            then 'invalid_value'
        when t.ride_id_occurrence > 1 then 'duplicate'
        when t.start_station_id is null or t.end_station_id is null then 'no_station'
        when s.is_outside_nyc or e.is_outside_nyc then 'outside_nyc'
        when t.duration_seconds < {{ var('min_trip_seconds') }}
          or t.duration_seconds > {{ var('max_trip_hours') }} * 3600
            then 'impossible_duration'
    end as reject_reason
from trips as t
cross join history_window as w
left join matches as s on t.start_station_id = s.trip_station_id
left join matches as e on t.end_station_id = e.trip_station_id
