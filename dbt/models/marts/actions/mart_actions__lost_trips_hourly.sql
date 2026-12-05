{{ config(tags=['live']) }}

-- Estimated trips lost today, per station and New York local hour, because the
-- station was empty (no bike to rent) or full (no dock to return).
--   empty_minutes   = snapshot time spent empty in the hour (fct_station_status.represented_seconds,
--                     split at hour boundaries, / 60)
--   lost_rentals    = expected departures for this station, weekday and hour x empty_minutes / 60
--   blocked_returns = expected arrivals for this station, weekday and hour x full_minutes / 60
--   revenue_at_risk_usd = lost_rentals x average fare (int_pricing__average_fare)
-- Expected values are history averages (January to October 2026), so 40 empty
-- minutes at a busy hour weigh more than a whole night empty.
-- "Today" is the New York date of the latest snapshot.
with today as (
    select cast(max(snapshot_at_ny) as date) as date_ny from {{ ref('fct_station_status') }}
),

-- A snapshot interval (at most a few minutes) can cross an hour boundary: the
-- part after the boundary is counted in the next hour.
interval_parts as (
    select
        station_key,
        station_state,
        snapshot_hour_ny as hour_start_ny,
        least(represented_seconds, date_diff('second', snapshot_at_ny, snapshot_hour_ny + interval 1 hour)) as seconds
    from {{ ref('fct_station_status') }}
    union all
    select
        station_key,
        station_state,
        snapshot_hour_ny + interval 1 hour,
        represented_seconds - date_diff('second', snapshot_at_ny, snapshot_hour_ny + interval 1 hour)
    from {{ ref('fct_station_status') }}
    where represented_seconds > date_diff('second', snapshot_at_ny, snapshot_hour_ny + interval 1 hour)
),

minutes_per_hour as (
    select
        p.station_key,
        p.hour_start_ny,
        sum(p.seconds) / 60.0 as observed_minutes,
        sum(p.seconds) filter (where p.station_state = 'empty') / 60.0 as empty_minutes,
        sum(p.seconds) filter (where p.station_state = 'full') / 60.0 as full_minutes
    from interval_parts as p
    join today on cast(p.hour_start_ny as date) = today.date_ny
    group by all
)

select
    m.station_key,
    d.station_name,
    m.hour_start_ny,
    hour(m.hour_start_ny) as hour_of_day,
    m.observed_minutes,
    coalesce(m.empty_minutes, 0) as empty_minutes,
    coalesce(m.full_minutes, 0) as full_minutes,
    e.avg_departures as expected_departures,
    e.avg_arrivals as expected_arrivals,
    e.station_key is not null as has_history,
    coalesce(e.avg_departures * coalesce(m.empty_minutes, 0) / 60.0, 0) as lost_rentals,
    coalesce(e.avg_arrivals * coalesce(m.full_minutes, 0) / 60.0, 0) as blocked_returns,
    coalesce(e.avg_departures * coalesce(m.empty_minutes, 0) / 60.0, 0) * p.average_fare_usd as revenue_at_risk_usd
from minutes_per_hour as m
join {{ ref('dim_station') }} as d on m.station_key = d.station_key
left join {{ ref('int_demand__station_weekday_hour') }} as e
    on m.station_key = e.station_key
   and isodow(m.hour_start_ny) = e.iso_weekday
   and hour(m.hour_start_ny) = e.hour_of_day
left join {{ ref('int_pricing__average_fare') }} as p on true
