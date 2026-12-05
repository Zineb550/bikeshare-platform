{{ config(tags=['live']) }}

-- Stations in the latest snapshot whose last_reported is older than
-- var stale_last_reported_minutes (or missing): the dock may be offline and its
-- counts outdated.
select
    station_key,
    station_name,
    station_state,
    last_reported_at_utc,
    (last_reported_at_utc at time zone 'UTC') at time zone 'America/New_York' as last_reported_at_ny,
    minutes_since_last_report,
    as_of_utc,
    as_of_ny
from {{ ref('mart_live__station_current') }}
where is_report_stale
