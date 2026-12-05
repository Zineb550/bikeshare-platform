{{ config(tags=['trips']) }}

-- Most used station-to-station routes over the history, round trips excluded,
-- limited to the var top_routes_limit busiest. The busiest routes are chosen
-- first and the exact median duration is computed for those only: an exact
-- median over all 1.5 million routes costs minutes for no benefit.
with route_counts as (
    select
        start_station_key,
        end_station_key,
        count(*) as trips,
        row_number() over (order by count(*) desc, start_station_key, end_station_key) as route_rank
    from {{ ref('fct_trips') }}
    where not is_round_trip
    group by start_station_key, end_station_key
    qualify route_rank <= {{ var('top_routes_limit') }}
),

route_details as (
    select
        t.start_station_key,
        t.end_station_key,
        median(t.duration_minutes) as median_duration_minutes,
        count(*) filter (where t.member_casual = 'member') / count(*) as member_share,
        count(*) filter (where t.rideable_type = 'electric_bike') / count(*) as ebike_share
    from {{ ref('fct_trips') }} as t
    semi join route_counts as r
        on t.start_station_key = r.start_station_key and t.end_station_key = r.end_station_key
    group by t.start_station_key, t.end_station_key
)

select
    r.start_station_key,
    s.station_name as start_station_name,
    s.latitude as start_latitude,
    s.longitude as start_longitude,
    r.end_station_key,
    e.station_name as end_station_name,
    e.latitude as end_latitude,
    e.longitude as end_longitude,
    r.trips,
    d.median_duration_minutes,
    d.member_share,
    d.ebike_share,
    r.route_rank
from route_counts as r
join route_details as d
    on r.start_station_key = d.start_station_key and r.end_station_key = d.end_station_key
join {{ ref('int_trips__station_lookup') }} as s on r.start_station_key = s.station_key
join {{ ref('int_trips__station_lookup') }} as e on r.end_station_key = e.station_key
