{{ config(tags=['live']) }}

-- Truck moves suggested from the latest snapshot.
--   fill_ratio = rentable bikes / (rentable bikes + free docks)
--   donors:    fill_ratio >= var donor_min_fill_ratio,
--              surplus = bikes above var rebalancing_target_fill_ratio
--   receivers: fill_ratio <= var receiver_max_fill_ratio,
--              deficit = bikes missing to reach the target fill ratio
-- Each receiver is paired with its nearest donor within
-- var rebalancing_max_distance_m (haversine). Receivers are served in order of
-- priority = expected departures in the next hour (history, same weekday and
-- hour); a donor gives bikes until its surplus is used up.
with stations as (
    select *,
           num_bikes_available + num_docks_available as usable_docks
    from {{ ref('mart_live__station_current') }}
    where station_state <> 'inactive'
      and num_bikes_available + num_docks_available > 0
),

next_hour as (
    select max(as_of_ny) + interval 1 hour as next_hour_ny from stations
),

donors as (
    select station_key, station_name, latitude, longitude, fill_ratio, num_bikes_available,
           cast(floor(num_bikes_available - {{ var('rebalancing_target_fill_ratio') }} * usable_docks) as integer) as surplus
    from stations
    where fill_ratio >= {{ var('donor_min_fill_ratio') }}
),

receivers as (
    select s.station_key, s.station_name, s.latitude, s.longitude, s.fill_ratio, s.num_bikes_available,
           cast(ceil({{ var('rebalancing_target_fill_ratio') }} * s.usable_docks - s.num_bikes_available) as integer) as deficit,
           coalesce(e.avg_departures, 0) as expected_departures_next_hour
    from stations as s
    cross join next_hour as n
    left join {{ ref('int_demand__station_weekday_hour') }} as e
        on s.station_key = e.station_key
       and e.iso_weekday = isodow(n.next_hour_ny)
       and e.hour_of_day = hour(n.next_hour_ny)
    where s.fill_ratio <= {{ var('receiver_max_fill_ratio') }}
),

nearest_donor as (
    select
        r.*,
        d.station_key as donor_station_key,
        d.station_name as donor_station_name,
        d.latitude as donor_latitude,
        d.longitude as donor_longitude,
        d.fill_ratio as donor_fill_ratio,
        d.surplus as donor_surplus,
        {{ haversine_m('r.latitude', 'r.longitude', 'd.latitude', 'd.longitude') }} as distance_m
    from receivers as r
    join donors as d
      on {{ haversine_m('r.latitude', 'r.longitude', 'd.latitude', 'd.longitude') }}
         <= {{ var('rebalancing_max_distance_m') }}
    where r.deficit > 0 and d.surplus > 0
    qualify row_number() over (partition by r.station_key order by distance_m, d.station_key) = 1
),

allocated as (
    select
        *,
        sum(deficit) over (
            partition by donor_station_key
            order by expected_departures_next_hour desc, station_key
            rows between unbounded preceding and 1 preceding
        ) as deficit_served_before
    from nearest_donor
)

select
    donor_station_key,
    donor_station_name,
    donor_latitude,
    donor_longitude,
    donor_fill_ratio,
    station_key as receiver_station_key,
    station_name as receiver_station_name,
    latitude as receiver_latitude,
    longitude as receiver_longitude,
    fill_ratio as receiver_fill_ratio,
    distance_m,
    least(deficit, donor_surplus - coalesce(deficit_served_before, 0)) as bikes_to_move,
    expected_departures_next_hour,
    rank() over (order by expected_departures_next_hour desc, distance_m) as priority_rank
from allocated
where donor_surplus - coalesce(deficit_served_before, 0) > 0
