{{ config(tags=['live', 'weather']) }}

-- Pre-rain rush alert: stations to empty before the next forecast rain onset.
-- Rows exist only when mart_rain__forecast_outlook holds a rain onset after the
-- current hour. A station is listed when
--   fill_ratio >= var rain_alert_min_fill_ratio and uplift > 1
-- where uplift is the station's own pre-rain uplift if reliable (expected
-- arrivals over all onsets >= var rain_uplift_min_expected_arrivals), else the
-- network uplift.
--   expected_arrivals       = usual arrivals in the pre-onset hour (weekday, hour)
--   expected_extra_arrivals = expected_arrivals x (uplift - 1)
--   docks_to_free           = max(0, ceil(expected_arrivals x uplift - free docks now))
with next_onset as (
    select min(hour_start_ny) as onset_hour_ny, min(hour_start_ny) - interval 1 hour as pre_onset_hour_ny
    from {{ ref('mart_rain__forecast_outlook') }}
    where is_rain_onset and hour_start_ny > date_trunc('hour', as_of_ny)
),

network as (
    select network_uplift from {{ ref('mart_rain__network_uplift') }} where day_type = 'all'
),

candidates as (
    select
        c.station_key,
        c.station_name,
        c.latitude,
        c.longitude,
        c.fill_ratio,
        c.num_bikes_available,
        c.num_docks_available,
        n.onset_hour_ny,
        n.pre_onset_hour_ny,
        case when u.is_uplift_reliable then u.uplift else nw.network_uplift end as uplift_used,
        case when u.is_uplift_reliable then 'station' else 'network' end as uplift_source,
        coalesce(e.avg_arrivals, 0) as expected_arrivals,
        c.as_of_ny
    from {{ ref('mart_live__station_current') }} as c
    cross join next_onset as n
    cross join network as nw
    left join {{ ref('mart_rain__onset_uplift_station') }} as u on c.station_key = u.station_key
    left join {{ ref('int_demand__station_weekday_hour') }} as e
        on c.station_key = e.station_key
       and e.iso_weekday = isodow(n.pre_onset_hour_ny)
       and e.hour_of_day = hour(n.pre_onset_hour_ny)
    where n.onset_hour_ny is not null
      and c.station_state <> 'inactive'
      and c.fill_ratio >= {{ var('rain_alert_min_fill_ratio') }}
)

select
    *,
    expected_arrivals * (uplift_used - 1) as expected_extra_arrivals,
    greatest(0, cast(ceil(expected_arrivals * uplift_used - num_docks_available) as integer)) as docks_to_free
from candidates
where uplift_used > 1
