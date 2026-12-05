{{ config(tags=['live']) }}

-- Interruptions of the station_status collection: consecutive snapshots more
-- than var collection_gap_minutes apart (the feed normally updates every minute).
with snapshot_times as (
    select distinct snapshot_at_utc from {{ ref('stg_gbfs__station_status') }}
),

gaps as (
    select
        snapshot_at_utc as gap_start_utc,
        lead(snapshot_at_utc) over (order by snapshot_at_utc) as gap_end_utc
    from snapshot_times
)

select
    gap_start_utc,
    gap_end_utc,
    (gap_start_utc at time zone 'UTC') at time zone 'America/New_York' as gap_start_ny,
    (gap_end_utc at time zone 'UTC') at time zone 'America/New_York' as gap_end_ny,
    date_diff('second', gap_start_utc, gap_end_utc) / 60.0 as gap_minutes
from gaps
where date_diff('second', gap_start_utc, gap_end_utc) > {{ var('collection_gap_minutes') }} * 60
