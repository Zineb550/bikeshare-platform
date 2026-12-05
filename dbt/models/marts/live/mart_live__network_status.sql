{{ config(tags=['live']) }}

-- Network summary at the latest snapshot.
--   active_stations      = stations not inactive (installed and renting or returning)
--   share_out_of_service = (empty_stations + full_stations) / active_stations
--   bikes_docked         = rentable bikes + disabled bikes at stations
--   ebike_share_of_available = rentable e-bikes / rentable bikes
select
    as_of_utc,
    as_of_ny,
    count(*) as stations_reporting,
    count(*) filter (where station_state <> 'inactive') as active_stations,
    count(*) filter (where station_state = 'empty') as empty_stations,
    count(*) filter (where station_state = 'full') as full_stations,
    count(*) filter (where station_state = 'inactive') as inactive_stations,
    (count(*) filter (where station_state in ('empty', 'full')))
        / nullif(count(*) filter (where station_state <> 'inactive'), 0) as share_out_of_service,
    sum(num_bikes_available) as bikes_available,
    sum(num_ebikes_available) as ebikes_available,
    sum(num_classic_bikes_available) as classic_bikes_available,
    sum(num_bikes_available + num_bikes_disabled) as bikes_docked,
    sum(num_ebikes_available) / nullif(sum(num_bikes_available), 0) as ebike_share_of_available,
    sum(num_bikes_disabled) as bikes_disabled,
    sum(num_docks_available) as docks_available,
    sum(num_docks_disabled) as docks_disabled,
    count(*) filter (where is_report_stale) as stations_report_stale
from {{ ref('mart_live__station_current') }}
group by as_of_utc, as_of_ny
