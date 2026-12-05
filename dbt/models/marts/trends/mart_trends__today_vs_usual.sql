{{ config(tags=['live']) }}

-- Today's departures per New York hour, estimated from the live feed, against a
-- usual day.
--   estimated_departures = sum over stations of the fall in rentable bikes between
--     consecutive snapshots (fct_station_status.bikes_dropped). A lower bound of
--     real departures: a rental and a return at the same station within one
--     minute cancel out. Truck pick-ups are counted as departures.
--   usual_departures = mean departures in that weekday and hour over the trip
--     history (January to October 2026; there is no November or December
--     history, so the comparison mixes seasons).
with as_of as (
    select max(snapshot_at_ny) as as_of_ny from {{ ref('fct_station_status') }}
),

live as (
    select
        f.snapshot_hour_ny as hour_start_ny,
        sum(f.bikes_dropped) as estimated_departures,
        count(distinct f.snapshot_at_utc) as snapshots_in_hour
    from {{ ref('fct_station_status') }} as f
    join as_of on cast(f.snapshot_at_ny as date) = cast(as_of.as_of_ny as date)
    group by f.snapshot_hour_ny
),

usual as (
    select iso_weekday, hour_of_day, avg(departures) as usual_departures, max(date_ny) as history_last_date
    from {{ ref('int_trips__network_hourly') }}
    group by all
)

select
    l.hour_start_ny,
    hour(l.hour_start_ny) as hour_of_day,
    l.estimated_departures,
    u.usual_departures,
    l.estimated_departures / nullif(u.usual_departures, 0) as ratio_to_usual,
    l.snapshots_in_hour,
    l.hour_start_ny + interval 1 hour <= a.as_of_ny as is_complete_hour,
    u.history_last_date,
    a.as_of_ny
from live as l
cross join as_of as a
left join usual as u
    on isodow(l.hour_start_ny) = u.iso_weekday and hour(l.hour_start_ny) = u.hour_of_day
