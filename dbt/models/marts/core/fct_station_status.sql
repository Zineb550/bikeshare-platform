{{ config(tags=['live']) }}

-- Station snapshots with the time each snapshot stands for and the run of
-- identical states it belongs to (gaps and islands).
--   represented_seconds: time until the station's next snapshot, capped at
--     var snapshot_max_interval_seconds (beyond that the collector was down and
--     the state is unknown); 0 for the latest snapshot.
--   state_run_number: increases each time the station changes state, so all
--     snapshots of one uninterrupted state share a number.
--   bikes_dropped: fall in rentable bikes since the previous snapshot (0 if it
--     rose or after a collection gap); used to estimate departures.
with snapshots as (
    select s.*
    from {{ ref('stg_gbfs__station_status') }} as s
    where s.station_id in (select gbfs_station_id from {{ ref('dim_station') }} where gbfs_station_id is not null)
),

with_neighbours as (
    select
        *,
        lead(snapshot_at_utc) over w as next_snapshot_at_utc,
        lag(snapshot_at_utc) over w as previous_snapshot_at_utc,
        lag(num_bikes_available) over w as previous_num_bikes_available,
        lag(station_state) over w as previous_station_state
    from snapshots
    window w as (partition by station_id order by snapshot_at_utc)
)

select
    station_id as station_key,
    snapshot_at_utc,
    snapshot_at_ny,
    date_trunc('hour', snapshot_at_ny) as snapshot_hour_ny,
    last_reported_at_utc,
    num_bikes_available,
    num_ebikes_available,
    num_classic_bikes_available,
    num_bikes_disabled,
    num_docks_available,
    num_docks_disabled,
    is_installed,
    is_renting,
    is_returning,
    station_state,
    least(
        coalesce(date_diff('second', snapshot_at_utc, next_snapshot_at_utc), 0),
        {{ var('snapshot_max_interval_seconds') }}
    ) as represented_seconds,
    previous_snapshot_at_utc is null as is_first_snapshot,
    sum(case when previous_station_state is distinct from station_state then 1 else 0 end)
        over (partition by station_id order by snapshot_at_utc rows unbounded preceding) as state_run_number,
    case
        when previous_snapshot_at_utc is not null
         and date_diff('second', previous_snapshot_at_utc, snapshot_at_utc) <= {{ var('snapshot_max_interval_seconds') }}
            then greatest(previous_num_bikes_available - num_bikes_available, 0)
        else 0
    end as bikes_dropped
from with_neighbours
