{{ config(tags=['trips']) }}

-- Link each trip station number to a GBFS station. Trip files use the GBFS
-- short_name as station id, so that is tried first; stations that closed or were
-- renumbered before collection started fall back to:
--   1. same name (case and spacing ignored), nearest if several;
--   2. nearest GBFS station within var station_match_max_distance_m.
-- Stations still unmatched get their own key 'trip:<number>' in dim_station.
with trip_stations as (
    select * from {{ ref('int_trips__station_ids') }}
),

gbfs as (
    select station_id, short_name, station_name, latitude, longitude, is_nyc,
           lower(regexp_replace(trim(station_name), '\s+', ' ', 'g')) as name_key
    from {{ ref('int_gbfs__station_latest') }}
),

candidates as (
    select t.trip_station_id, g.station_id, g.is_nyc, 1 as method_rank, 'short_name' as match_method,
           {{ haversine_m('t.latitude', 't.longitude', 'g.latitude', 'g.longitude') }} as distance_m
    from trip_stations as t
    join gbfs as g on t.trip_station_id = g.short_name
    union all
    select t.trip_station_id, g.station_id, g.is_nyc, 2, 'name',
           {{ haversine_m('t.latitude', 't.longitude', 'g.latitude', 'g.longitude') }}
    from trip_stations as t
    join gbfs as g on lower(regexp_replace(trim(t.station_name), '\s+', ' ', 'g')) = g.name_key
    union all
    select t.trip_station_id, g.station_id, g.is_nyc, 3, 'nearest_coordinates',
           {{ haversine_m('t.latitude', 't.longitude', 'g.latitude', 'g.longitude') }}
    from trip_stations as t
    cross join gbfs as g
    where {{ haversine_m('t.latitude', 't.longitude', 'g.latitude', 'g.longitude') }}
          <= {{ var('station_match_max_distance_m') }}
),

best as (
    select *
    from candidates
    qualify row_number() over (
        partition by trip_station_id order by method_rank, distance_m nulls last, station_id
    ) = 1
)

select
    t.trip_station_id,
    t.station_name as trip_station_name,
    t.latitude as trip_latitude,
    t.longitude as trip_longitude,
    t.trip_ends,
    t.first_trip_date,
    t.last_trip_date,
    b.station_id as gbfs_station_id,
    coalesce(b.match_method, 'unmatched') as match_method,
    b.distance_m as match_distance_m,
    -- out of scope: matched to a Jersey City / Hoboken station, or numbered like one
    case
        when b.station_id is not null then not b.is_nyc
        else (
            {% for prefix in var('non_nyc_short_name_prefixes') %}
            upper(t.trip_station_id) like '{{ prefix }}%'{% if not loop.last %} or {% endif %}
            {% endfor %}
        )
    end as is_outside_nyc,
    coalesce(b.station_id, 'trip:' || t.trip_station_id) as station_key
from trip_stations as t
left join best as b on t.trip_station_id = b.trip_station_id
