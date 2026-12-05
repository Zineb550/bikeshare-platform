{{ config(tags=['live']) }}

-- Share of observed time each station spent empty or full since collection
-- started. Observed time = sum of represented_seconds while the station was
-- active (inactive periods are excluded from the denominator).
--   empty_share = empty seconds / observed active seconds
--   full_share  = full seconds / observed active seconds
select
    f.station_key,
    d.station_name,
    d.latitude,
    d.longitude,
    min(f.snapshot_at_utc) as observed_since_utc,
    sum(f.represented_seconds) filter (where f.station_state <> 'inactive') / 3600.0 as observed_active_hours,
    sum(f.represented_seconds) filter (where f.station_state = 'empty') / 3600.0 as empty_hours,
    sum(f.represented_seconds) filter (where f.station_state = 'full') / 3600.0 as full_hours,
    coalesce(sum(f.represented_seconds) filter (where f.station_state = 'empty'), 0)
        / nullif(sum(f.represented_seconds) filter (where f.station_state <> 'inactive'), 0) as empty_share,
    coalesce(sum(f.represented_seconds) filter (where f.station_state = 'full'), 0)
        / nullif(sum(f.represented_seconds) filter (where f.station_state <> 'inactive'), 0) as full_share,
    coalesce(sum(f.represented_seconds) filter (where f.station_state in ('empty', 'full')), 0)
        / nullif(sum(f.represented_seconds) filter (where f.station_state <> 'inactive'), 0) as problem_share
from {{ ref('fct_station_status') }} as f
join {{ ref('dim_station') }} as d on f.station_key = d.station_key
group by f.station_key, d.station_name, d.latitude, d.longitude
