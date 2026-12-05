{{ config(tags=['trips']) }}

-- Every station number used in the trip files, with the name and position the
-- trips give it. Classic-bike coordinates are the dock position, e-bike ones are
-- GPS fixes, so the median of classic coordinates is preferred.
with trip_ends as (
    select start_station_id as trip_station_id, start_station_name as station_name,
           start_latitude as latitude, start_longitude as longitude,
           rideable_type, cast(started_at_ny as date) as trip_date
    from {{ ref('stg_trips__trips') }}
    where ride_id_occurrence = 1 and start_station_id is not null
    union all
    select end_station_id, end_station_name, end_latitude, end_longitude,
           rideable_type, cast(ended_at_ny as date)
    from {{ ref('stg_trips__trips') }}
    where ride_id_occurrence = 1 and end_station_id is not null
)

select
    trip_station_id,
    mode(station_name) as station_name,
    coalesce(median(latitude) filter (where rideable_type = 'classic_bike'), median(latitude)) as latitude,
    coalesce(median(longitude) filter (where rideable_type = 'classic_bike'), median(longitude)) as longitude,
    count(*) as trip_ends,
    min(trip_date) as first_trip_date,
    max(trip_date) as last_trip_date
from trip_ends
group by trip_station_id
