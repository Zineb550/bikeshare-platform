{{ config(tags=['live']) }}

-- Today's lost trips per station (sum of mart_actions__lost_trips_hourly),
-- ranked by lost_trips = lost_rentals + blocked_returns.
select
    l.station_key,
    l.station_name,
    d.latitude,
    d.longitude,
    sum(l.empty_minutes) as empty_minutes,
    sum(l.full_minutes) as full_minutes,
    sum(l.lost_rentals) as lost_rentals,
    sum(l.blocked_returns) as blocked_returns,
    sum(l.lost_rentals) + sum(l.blocked_returns) as lost_trips,
    sum(l.revenue_at_risk_usd) as revenue_at_risk_usd,
    bool_or(l.has_history) as has_history,
    rank() over (order by sum(l.lost_rentals) + sum(l.blocked_returns) desc) as lost_trips_rank
from {{ ref('mart_actions__lost_trips_hourly') }} as l
join {{ ref('dim_station') }} as d on l.station_key = d.station_key
group by l.station_key, l.station_name, d.latitude, d.longitude
