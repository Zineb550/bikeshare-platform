{{
  config(
    materialized='incremental',
    unique_key=['station_id', 'snapshot_at_utc'],
    incremental_strategy='delete+insert',
    tags=['live']
  )
}}

-- One row per station and feed snapshot. Incremental: only rows loaded since
-- the last run are read, so the 5-minute job stays fast as history grows.
-- Duplicate snapshots (same station_id + last_updated, e.g. two collectors
-- running during a switch) are removed here.
with new_rows as (
    select *
    from {{ source('raw', 'gbfs_station_status') }}
    {% if is_incremental() %}
    where loaded_at > (select coalesce(max(loaded_at), '1970-01-01'::timestamptz) from {{ this }})
    {% endif %}
),

-- stations known to be outside New York are dropped; stations not yet described
-- by station_information are kept and resolved against dim_station later
non_nyc as (
    select distinct station_id
    from {{ ref('stg_gbfs__station_information') }}
    where not is_nyc
)

select
    s.station_id,
    to_timestamp(s.feed_last_updated) at time zone 'UTC' as snapshot_at_utc,
    to_timestamp(s.feed_last_updated) at time zone 'America/New_York' as snapshot_at_ny,
    case when s.last_reported >= {{ var('min_valid_epoch') }}
         then to_timestamp(s.last_reported) at time zone 'UTC' end as last_reported_at_utc,
    s.num_bikes_available,
    s.num_ebikes_available,
    s.num_bikes_available - s.num_ebikes_available as num_classic_bikes_available,
    s.num_bikes_disabled,
    s.num_docks_available,
    s.num_docks_disabled,
    s.is_installed = 1 as is_installed,
    s.is_renting = 1 as is_renting,
    s.is_returning = 1 as is_returning,
    case
        when s.is_installed = 0 or (s.is_renting = 0 and s.is_returning = 0) then 'inactive'
        -- no rentable bike and no free dock: a maintenance problem, not a rebalancing one
        when s.num_bikes_available = 0 and s.num_docks_available = 0 then 'inactive'
        when s.is_renting = 1 and s.num_bikes_available = 0 then 'empty'
        when s.is_returning = 1 and s.num_docks_available = 0 then 'full'
        else 'ok'
    end as station_state,
    s.fetched_at_utc,
    s.source_file,
    s.loaded_at
from new_rows as s
where s.station_id not in (select station_id from non_nyc)
qualify row_number() over (partition by s.station_id, s.feed_last_updated order by s.loaded_at, s.source_file) = 1
