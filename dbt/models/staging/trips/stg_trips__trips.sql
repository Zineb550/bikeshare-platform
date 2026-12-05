{{ config(tags=['trips']) }}

-- Trip rows typed. Nothing is dropped here: validation happens in
-- int_trips__validated so every rejected row can be counted by reason.
-- started_at / ended_at are New York local time in the source files.
with typed as (
    select
        nullif(trim(ride_id), '') as ride_id,
        lower(trim(rideable_type)) as rideable_type,
        lower(trim(member_casual)) as member_casual,
        try_cast(started_at as timestamp) as started_at_ny,
        try_cast(ended_at as timestamp) as ended_at_ny,
        nullif(trim(start_station_id), '') as start_station_id,
        nullif(trim(start_station_name), '') as start_station_name,
        nullif(trim(end_station_id), '') as end_station_id,
        nullif(trim(end_station_name), '') as end_station_name,
        try_cast(start_lat as double) as start_latitude,
        try_cast(start_lng as double) as start_longitude,
        try_cast(end_lat as double) as end_latitude,
        try_cast(end_lng as double) as end_longitude,
        source_month,
        source_file,
        loaded_at
    from {{ source('raw', 'trips') }}
)

select
    *,
    date_diff('second', started_at_ny, ended_at_ny) as duration_seconds,
    -- 1 for the first copy of a ride_id (earliest month file), 2+ for repeats
    row_number() over (partition by ride_id order by source_month, source_file) as ride_id_occurrence
from typed
