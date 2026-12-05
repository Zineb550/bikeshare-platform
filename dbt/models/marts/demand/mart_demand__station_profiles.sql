{{ config(tags=['trips']) }}

-- Commuter or leisure profile of each station, from its departures:
--   weekday_peak_share = departures on weekdays in var weekday_peak_hours / departures
--   weekend_share      = departures on Saturday or Sunday / departures
--   casual_share       = departures by casual riders / departures
--   profile = 'commuter' if weekday_peak_share >= var commuter_min_weekday_peak_share
--                         and casual_share <= var commuter_max_casual_share
--             'leisure'  if weekend_share >= var leisure_min_weekend_share
--                         or casual_share >= var leisure_min_casual_share
--             'mixed'    otherwise
--             'insufficient_data' below var profile_min_departures departures
with shares as (
    select
        start_station_key as station_key,
        count(*) as departures,
        count(*) filter (where not is_weekend and start_hour_of_day in {{ sql_list(var('weekday_peak_hours')) }})
            / count(*) as weekday_peak_share,
        count(*) filter (where is_weekend) / count(*) as weekend_share,
        count(*) filter (where member_casual = 'casual') / count(*) as casual_share
    from {{ ref('fct_trips') }}
    group by start_station_key
)

select
    sh.station_key,
    s.station_name,
    s.latitude,
    s.longitude,
    sh.departures,
    sh.weekday_peak_share,
    sh.weekend_share,
    sh.casual_share,
    case
        when sh.departures < {{ var('profile_min_departures') }} then 'insufficient_data'
        when sh.weekday_peak_share >= {{ var('commuter_min_weekday_peak_share') }}
         and sh.casual_share <= {{ var('commuter_max_casual_share') }} then 'commuter'
        when sh.weekend_share >= {{ var('leisure_min_weekend_share') }}
          or sh.casual_share >= {{ var('leisure_min_casual_share') }} then 'leisure'
        else 'mixed'
    end as profile
from shares as sh
join {{ ref('int_trips__station_lookup') }} as s on sh.station_key = s.station_key
