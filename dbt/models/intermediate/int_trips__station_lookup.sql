{{ config(tags=['trips']) }}

-- Name and position per station_key as seen in the trip history. Batch marts use
-- this instead of dim_station so they do not depend on live models and are not
-- rebuilt every 5 minutes. When several trip numbers map to one station, the one
-- with most trips gives the name.
select
    station_key,
    arg_max(trip_station_name, trip_ends) as station_name,
    arg_max(trip_latitude, trip_ends) as latitude,
    arg_max(trip_longitude, trip_ends) as longitude
from {{ ref('int_trips__station_match') }}
where not is_outside_nyc
group by station_key
