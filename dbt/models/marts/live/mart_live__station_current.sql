{{ config(tags=['live']) }}

-- State of every New York station in the latest snapshot, and how long it has
-- been in that state. minutes_in_state runs from the first snapshot of the
-- current uninterrupted state to the latest snapshot. When that state already
-- held at the station's first collected snapshot, the true duration is longer:
-- is_duration_lower_bound is then true and the value means "at least".
with as_of as (
    select max(snapshot_at_utc) as as_of_utc from {{ ref('fct_station_status') }}
),

latest as (
    select f.*
    from {{ ref('fct_station_status') }} as f
    join as_of on f.snapshot_at_utc = as_of.as_of_utc
),

current_runs as (
    select
        f.station_key,
        min(f.snapshot_at_utc) as state_since_utc,
        bool_or(f.is_first_snapshot) as is_duration_lower_bound
    from {{ ref('fct_station_status') }} as f
    join latest as l on f.station_key = l.station_key and f.state_run_number = l.state_run_number
    group by f.station_key
)

select
    l.station_key,
    d.short_name,
    d.station_name,
    d.latitude,
    d.longitude,
    d.capacity,
    l.station_state,
    l.num_bikes_available,
    l.num_ebikes_available,
    l.num_classic_bikes_available,
    l.num_bikes_disabled,
    l.num_docks_available,
    l.num_docks_disabled,
    case when l.num_bikes_available + l.num_docks_available > 0
         then l.num_bikes_available / (l.num_bikes_available + l.num_docks_available) end as fill_ratio,
    r.state_since_utc,
    (r.state_since_utc at time zone 'UTC') at time zone 'America/New_York' as state_since_ny,
    date_diff('second', r.state_since_utc, l.snapshot_at_utc) / 60.0 as minutes_in_state,
    r.is_duration_lower_bound,
    l.last_reported_at_utc,
    date_diff('second', l.last_reported_at_utc, l.snapshot_at_utc) / 60.0 as minutes_since_last_report,
    l.last_reported_at_utc is null
        or date_diff('second', l.last_reported_at_utc, l.snapshot_at_utc) > {{ var('stale_last_reported_minutes') }} * 60
        as is_report_stale,
    l.snapshot_at_utc as as_of_utc,
    l.snapshot_at_ny as as_of_ny
from latest as l
join current_runs as r on l.station_key = r.station_key
join {{ ref('dim_station') }} as d on l.station_key = d.station_key
