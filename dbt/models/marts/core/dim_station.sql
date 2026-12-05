{{ config(tags=['live']) }}

-- New York stations, from two origins:
--   gbfs:       every New York station seen in station_information since collection
--               started (latest attributes); key = GBFS station_id.
--   trips_only: station numbers found in the trip history that match no GBFS
--               station (closed or renumbered before collection started);
--               key = 'trip:<number>', attributes taken from the trips.
with status_span as (
    select station_id, min(snapshot_at_utc) as first_snapshot_at_utc, max(snapshot_at_utc) as last_snapshot_at_utc
    from {{ ref('stg_gbfs__station_status') }}
    group by station_id
),

trip_ids as (
    -- several trip numbers can point to the same GBFS station (renumbering)
    select gbfs_station_id, string_agg(trip_station_id, ', ' order by trip_station_id) as trip_station_ids
    from {{ ref('int_trips__station_match') }}
    where gbfs_station_id is not null
    group by gbfs_station_id
),

gbfs_stations as (
    select
        i.station_id as station_key,
        i.station_id as gbfs_station_id,
        i.short_name,
        i.station_name,
        i.latitude,
        i.longitude,
        i.capacity,
        i.region_name,
        'gbfs' as station_origin,
        t.trip_station_ids,
        s.first_snapshot_at_utc,
        s.last_snapshot_at_utc
    from {{ ref('int_gbfs__station_latest') }} as i
    left join status_span as s on i.station_id = s.station_id
    left join trip_ids as t on i.station_id = t.gbfs_station_id
    where i.is_nyc
),

trips_only as (
    select
        station_key,
        cast(null as varchar) as gbfs_station_id,
        trip_station_id as short_name,
        trip_station_name as station_name,
        trip_latitude as latitude,
        trip_longitude as longitude,
        cast(null as bigint) as capacity,
        cast(null as varchar) as region_name,
        'trips_only' as station_origin,
        trip_station_id as trip_station_ids,
        cast(null as timestamp) as first_snapshot_at_utc,
        cast(null as timestamp) as last_snapshot_at_utc
    from {{ ref('int_trips__station_match') }}
    where match_method = 'unmatched' and not is_outside_nyc
)

select * from gbfs_stations
union all
select * from trips_only
