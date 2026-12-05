{{ config(tags=['live']) }}

-- Network totals per New York hour of today (sum of mart_actions__lost_trips_hourly).
select
    hour_start_ny,
    sum(lost_rentals) as lost_rentals,
    sum(blocked_returns) as blocked_returns,
    sum(revenue_at_risk_usd) as revenue_at_risk_usd,
    count(*) filter (where empty_minutes > 0) as stations_empty_some_time,
    count(*) filter (where full_minutes > 0) as stations_full_some_time
from {{ ref('mart_actions__lost_trips_hourly') }}
group by hour_start_ny
