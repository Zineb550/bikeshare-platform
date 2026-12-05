{{ config(tags=['trips', 'weather']) }}

-- Does a station receive more bikes in the dry hour just before rain starts?
-- For every rain onset in the history (dry hour followed by a rainy hour, see
-- int_weather__hourly_classes) and every station open at that time:
--   actual_arrivals   = arrivals in the pre-onset hour (0 if none)
--   expected_arrivals = the station's average arrivals for that weekday and hour
--   uplift = sum(actual_arrivals) / sum(expected_arrivals) over all onsets
-- uplift > 1 means riders return bikes there more than usual before rain.
with onsets as (
    select hour_start_ny as pre_onset_hour_ny
    from {{ ref('int_weather__hourly_classes') }}
    where is_pre_onset
      and hour_start_ny between (select min(hour_start_ny) from {{ ref('int_trips__history_calendar') }})
                            and (select max(hour_start_ny) from {{ ref('int_trips__history_calendar') }})
),

station_span as (
    select station_key, min(hour_start_ny) as first_hour_ny
    from {{ ref('int_trips__station_hourly') }}
    group by station_key
),

station_onsets as (
    select s.station_key, o.pre_onset_hour_ny
    from station_span as s
    join onsets as o on o.pre_onset_hour_ny >= s.first_hour_ny
)

select
    so.station_key,
    l.station_name,
    l.latitude,
    l.longitude,
    count(*) as onsets_observed,
    sum(coalesce(h.arrivals, 0)) as actual_arrivals,
    sum(e.avg_arrivals) as expected_arrivals,
    sum(coalesce(h.arrivals, 0)) / nullif(sum(e.avg_arrivals), 0) as uplift,
    sum(e.avg_arrivals) >= {{ var('rain_uplift_min_expected_arrivals') }} as is_uplift_reliable
from station_onsets as so
left join {{ ref('int_trips__station_hourly') }} as h
    on so.station_key = h.station_key and so.pre_onset_hour_ny = h.hour_start_ny
join {{ ref('int_demand__station_weekday_hour') }} as e
    on so.station_key = e.station_key
   and isodow(so.pre_onset_hour_ny) = e.iso_weekday
   and hour(so.pre_onset_hour_ny) = e.hour_of_day
join {{ ref('int_trips__station_lookup') }} as l on so.station_key = l.station_key
group by so.station_key, l.station_name, l.latitude, l.longitude
