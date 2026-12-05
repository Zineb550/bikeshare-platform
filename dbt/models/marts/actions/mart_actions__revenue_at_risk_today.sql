{{ config(tags=['live']) }}

-- Network totals for today: lost rentals, blocked returns and revenue at risk
-- (= lost rentals x average fare), with the fare inputs so the dashboard can
-- state where each number comes from.
with totals as (
    select
        min(hour_start_ny) as first_hour_ny,
        max(hour_start_ny) as last_hour_ny,
        sum(lost_rentals) as lost_rentals,
        sum(blocked_returns) as blocked_returns,
        sum(revenue_at_risk_usd) as revenue_at_risk_usd,
        count(distinct station_key) filter (where empty_minutes > 0 or full_minutes > 0) as stations_affected
    from {{ ref('mart_actions__lost_trips_hourly') }}
)

select
    cast(t.first_hour_ny as date) as date_ny,
    t.first_hour_ny,
    t.last_hour_ny,
    t.lost_rentals,
    t.blocked_returns,
    t.revenue_at_risk_usd,
    t.stations_affected,
    p.average_fare_usd,
    p.ebike_fare_usd,
    p.ebike_unlock_usd,
    p.ebike_per_minute_usd,
    p.median_ebike_minutes,
    p.classic_fare_usd,
    p.ebike_trip_share,
    p.ebike_price_from_feed,
    p.per_minute_from_feed
from totals as t
left join {{ ref('int_pricing__average_fare') }} as p on true
