{{ config(tags=['trips']) }}

-- Departures and arrivals per station and New York local hour, for hours with
-- at least one trip (zero hours are added by the averaging models).
with departures as (
    select start_station_key as station_key, date_trunc('hour', started_at_ny) as hour_start_ny,
           count(*) as departures
    from {{ ref('int_trips__validated') }}
    where reject_reason is null
    group by all
),

arrivals as (
    select end_station_key as station_key, date_trunc('hour', ended_at_ny) as hour_start_ny,
           count(*) as arrivals
    from {{ ref('int_trips__validated') }}
    where reject_reason is null
    group by all
)

select
    coalesce(d.station_key, a.station_key) as station_key,
    coalesce(d.hour_start_ny, a.hour_start_ny) as hour_start_ny,
    coalesce(d.departures, 0) as departures,
    coalesce(a.arrivals, 0) as arrivals
from departures as d
full outer join arrivals as a
    on d.station_key = a.station_key and d.hour_start_ny = a.hour_start_ny
