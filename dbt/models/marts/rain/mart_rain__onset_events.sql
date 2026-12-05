{{ config(tags=['trips', 'weather']) }}

-- Every rain onset in the trip history with network-wide arrivals in the dry
-- hour before it, against the usual arrivals for that weekday and hour.
--   network_uplift = actual_arrivals / expected_arrivals
with onsets as (
    select w.hour_start_ny as pre_onset_hour_ny, w.hour_start_ny + interval 1 hour as onset_hour_ny,
           lead(w.precipitation_mm) over (order by w.hour_start_ny) as onset_precipitation_mm,
           w.is_pre_onset
    from {{ ref('int_weather__hourly_classes') }} as w
),

actual as (
    select hour_start_ny, sum(arrivals) as arrivals
    from {{ ref('int_trips__station_hourly') }}
    group by hour_start_ny
),

expected as (
    select iso_weekday, hour_of_day, sum(avg_arrivals) as expected_arrivals
    from {{ ref('int_demand__station_weekday_hour') }}
    group by all
)

select
    o.pre_onset_hour_ny,
    o.onset_hour_ny,
    o.onset_precipitation_mm,
    isodow(o.pre_onset_hour_ny) >= 6 as is_weekend,
    coalesce(a.arrivals, 0) as actual_arrivals,
    e.expected_arrivals,
    coalesce(a.arrivals, 0) / nullif(e.expected_arrivals, 0) as network_uplift
from onsets as o
join expected as e
    on isodow(o.pre_onset_hour_ny) = e.iso_weekday and hour(o.pre_onset_hour_ny) = e.hour_of_day
left join actual as a on o.pre_onset_hour_ny = a.hour_start_ny
where o.is_pre_onset
  and o.pre_onset_hour_ny between (select min(hour_start_ny) from {{ ref('int_trips__history_calendar') }})
                              and (select max(hour_start_ny) from {{ ref('int_trips__history_calendar') }})
