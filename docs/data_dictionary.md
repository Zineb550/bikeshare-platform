# Data dictionary

Every model and column of the dbt project, in the warehouse schemas `staging`,
`intermediate` and `marts`. The same descriptions, with lineage and tests, are in
the dbt docs site (see the README, section dbt documentation). This file is
rendered from the model yml files in `dbt/models/`; those files are the source.

Raw tables (schema `raw`) are written by the loaders, not by dbt: they are
described as dbt sources in `dbt/models/staging/_sources.yml` and listed at the end.

## Staging

### `staging.stg_gbfs__regions`

One row = one GBFS region (latest name seen). Used to tell New York stations from Jersey City and Hoboken.

| Column | Description |
|---|---|
| `region_id` | GBFS region identifier. |
| `region_name` | Region name as published (e.g. NYC District, JC District, Hoboken District). |
| `feed_updated_at_utc` | last_updated of the system_regions file the name comes from, UTC. |

### `staging.stg_gbfs__station_information`

One row = one station in one station_information snapshot (deduplicated on station_id + feed last_updated). Keeps the history of names, positions and capacities. `is_nyc` is the single place where the New York scope is decided: region name in var nyc_region_names, or, when region_id is missing or unknown, a short_name not starting with a var non_nyc_short_name_prefixes prefix.

| Column | Description |
|---|---|
| `station_id` | GBFS station identifier. |
| `short_name` | Public station number (e.g. 6560.01). Trip files use it as start/end_station_id. |
| `station_name` | Station name (street corner). |
| `latitude` | WGS84 latitude. |
| `longitude` | WGS84 longitude. |
| `capacity` | Number of docks. 0 for some virtual or temporary stations. |
| `region_id` | GBFS region; missing for a few stations. |
| `region_name` | Region name from stg_gbfs__regions. |
| `station_type` | Station type as published (classic). |
| `info_updated_at_utc` | last_updated of the station_information snapshot, UTC. |
| `is_nyc` | True if the station is in New York City (see model description). |

### `staging.stg_gbfs__station_status`

One row = one New York station in one station_status snapshot, i.e. one station_id + feed last_updated pair (duplicates from overlapping collectors removed). Incremental on loaded_at. Stations known to be outside New York are excluded. station_state is: inactive (not installed, or neither renting nor returning, or no rentable bike and no free dock), empty (renting and no bike available), full (returning and no dock available), otherwise ok.

| Column | Description |
|---|---|
| `station_id` | GBFS station identifier. |
| `snapshot_at_utc` | Feed last_updated converted to a UTC timestamp; identifies the snapshot. |
| `snapshot_at_ny` | Same instant in New York local time. |
| `last_reported_at_utc` | When the station last reported, UTC. Null when the feed gives a placeholder value before 2020. |
| `num_bikes_available` | Rentable bikes (classic + electric). |
| `num_ebikes_available` | Rentable electric bikes. |
| `num_classic_bikes_available` | num_bikes_available minus num_ebikes_available. |
| `num_bikes_disabled` | Docked bikes that cannot be rented. |
| `num_docks_available` | Free working docks. |
| `num_docks_disabled` | Docks out of order. |
| `is_installed` | Station physically installed. |
| `is_renting` | Station allows rentals. |
| `is_returning` | Station accepts returns. |
| `station_state` | inactive, empty, full or ok (see model description). |
| `fetched_at_utc` | When the collector fetched the file, UTC. |
| `source_file` | Raw file the row comes from. |
| `loaded_at` | When the row reached the raw layer; drives the incremental load. |

### `staging.stg_gbfs__pricing_plans`

One row = one GBFS pricing plan (latest version). The per-minute price is parsed from the plan description because GBFS 1.1 has no numeric field for it.

| Column | Description |
|---|---|
| `plan_id` | Plan identifier (e.g. EBIKE_SINGLE_RIDE). |
| `plan_name` | Plan name as published. |
| `currency` | ISO currency code. |
| `unlock_price` | Price field of the plan (the unlock fee), in currency units. |
| `per_minute_price` | Per-minute price parsed from the description; null if absent. |
| `description` | Plan description as published. |
| `feed_updated_at_utc` | last_updated of the pricing file, UTC. |

### `staging.stg_trips__trips`

One row = one line of the monthly trip CSV files, typed. Nothing is filtered: int_trips__validated decides which rows are valid. started_at_ny / ended_at_ny are New York local time, as published.

| Column | Description |
|---|---|
| `ride_id` | Trip identifier from Citi Bike. |
| `rideable_type` | classic_bike or electric_bike (lower-cased). |
| `member_casual` | member (annual subscriber) or casual (single ride / day pass). |
| `started_at_ny` | Trip start, New York local time. Null if the text could not be parsed. |
| `ended_at_ny` | Trip end, New York local time. Null if the text could not be parsed. |
| `start_station_id` | Start station number; equals GBFS short_name. |
| `start_station_name` | Start station name at the time of the trip. |
| `end_station_id` | End station number; equals GBFS short_name. Missing for some e-bike trips ended outside a station. |
| `end_station_name` | End station name at the time of the trip. |
| `start_latitude` | Start latitude (station position for classic bikes, GPS for e-bikes). |
| `start_longitude` | Start longitude. |
| `end_latitude` | End latitude. |
| `end_longitude` | End longitude. |
| `source_month` | Month of the zip the row was loaded from (YYYY-MM). |
| `source_file` | CSV part the row was read from. |
| `loaded_at` | When the month was loaded. |
| `duration_seconds` | ended_at_ny minus started_at_ny, in seconds. |
| `ride_id_occurrence` | 1 for the first row of a ride_id (earliest month file), 2 and more for duplicates. |

### `staging.stg_weather__hourly`

One row = one New York local hour of weather. Archive values win over forecast values; within a source the latest fetch wins; archive hours that had not ended when the archive was fetched are discarded (they are model output).

| Column | Description |
|---|---|
| `hour_start_ny` | Start of the hour, New York local time (same clock as trip times). |
| `temperature_c` | Air temperature at 2 m, degrees Celsius. |
| `precipitation_mm` | Total precipitation (rain + showers + snow water equivalent) in the hour, mm. |
| `rain_mm` | Liquid rain in the hour, mm. |
| `snowfall_cm` | Snowfall in the hour, cm. |
| `wind_speed_kmh` | Wind speed at 10 m, km/h. |
| `weather_code` | WMO weather code. |
| `weather_source` | archive or forecast. |
| `is_forecast` | True when the value is a forecast for an hour that had not started at fetch time. |
| `fetched_at_utc` | When the response holding the value was fetched, UTC. |

## Intermediate

### `intermediate.int_gbfs__station_latest`

One row = one GBFS station ever seen in station_information (any region), with its latest attributes.

| Column | Description |
|---|---|
| `station_id` | GBFS station identifier. |
| `short_name` | Public station number, the id used in trip files. |
| `station_name` | Latest station name. |
| `latitude` | Latest latitude. |
| `longitude` | Latest longitude. |
| `capacity` | Latest number of docks. |
| `region_id` | GBFS region id. |
| `region_name` | GBFS region name. |
| `station_type` | Station type as published. |
| `info_updated_at_utc` | last_updated of the snapshot the attributes come from, UTC. |
| `is_nyc` | True if the station is in New York City. |

### `intermediate.int_trips__station_ids`

One row = one station number used in the trip history (start or end), with the most frequent name, the median position (classic-bike trips preferred, as their coordinates are the dock position) and how often it appears.

| Column | Description |
|---|---|
| `trip_station_id` | Station number from the trip files. |
| `station_name` | Most frequent station name for this number. |
| `latitude` | Median latitude of trip ends at this number. |
| `longitude` | Median longitude of trip ends at this number. |
| `trip_ends` | Number of trip starts plus trip ends at this number (first copy of each ride). |
| `first_trip_date` | First New York date with a trip at this number. |
| `last_trip_date` | Last New York date with a trip at this number. |

### `intermediate.int_trips__station_match`

One row = one trip station number and the GBFS station it is linked to. Methods, in order: short_name (trip number = GBFS short_name), name (same normalised name, nearest if several), nearest_coordinates (closest GBFS station within var station_match_max_distance_m), unmatched. station_key is the GBFS station_id when matched, else 'trip:<number>'.

| Column | Description |
|---|---|
| `trip_station_id` | Station number from the trip files. |
| `trip_station_name` | Most frequent trip name for the number. |
| `trip_latitude` | Median trip latitude for the number. |
| `trip_longitude` | Median trip longitude for the number. |
| `trip_ends` | Trip starts plus ends at the number. |
| `first_trip_date` | First trip date at the number. |
| `last_trip_date` | Last trip date at the number. |
| `gbfs_station_id` | Linked GBFS station; null when unmatched. |
| `match_method` | short_name, name, nearest_coordinates or unmatched. |
| `match_distance_m` | Distance between the trip median position and the GBFS position, metres. |
| `is_outside_nyc` | True if the number belongs to Jersey City or Hoboken (by the matched station or the number prefix). |
| `station_key` | Key into dim_station. |

### `intermediate.int_trips__validated`

One row = one trip CSV line, with reject_reason (null when the trip is valid) and the station_key of both ends. Reasons, first match wins: bad_timestamp, outside_history, invalid_value, duplicate, no_station, outside_nyc, impossible_duration (see the model SQL for the exact rules).

| Column | Description |
|---|---|
| `ride_id` | Trip identifier. |
| `rideable_type` | classic_bike or electric_bike. |
| `member_casual` | member or casual. |
| `started_at_ny` | Trip start, New York local time. |
| `ended_at_ny` | Trip end, New York local time. |
| `duration_seconds` | Trip duration in seconds. |
| `start_station_id` | Start station number. |
| `end_station_id` | End station number. |
| `start_station_key` | dim_station key of the start station. |
| `end_station_key` | dim_station key of the end station. |
| `source_month` | Month file the row comes from. |
| `reject_reason` | Why the row is not used, null if valid. |

### `intermediate.int_trips__station_lookup`

One row = one New York station_key found in the trip history, with a name and position taken from the trips. Lets batch marts avoid depending on live models.

| Column | Description |
|---|---|
| `station_key` | dim_station key. |
| `station_name` | Name of the trip number with the most trips for this key. |
| `latitude` | Median trip latitude. |
| `longitude` | Median trip longitude. |

### `intermediate.int_trips__station_hourly`

One row = one station and one New York local hour with at least one departure or arrival.

| Column | Description |
|---|---|
| `station_key` | dim_station key. |
| `hour_start_ny` | Start of the hour, New York local time. |
| `departures` | Valid trips starting at the station in the hour. |
| `arrivals` | Valid trips ending at the station in the hour. |

### `intermediate.int_trips__history_calendar`

One row = one New York local hour between the first and the last day of the trip history.

| Column | Description |
|---|---|
| `hour_start_ny` | Start of the hour, New York local time. |
| `date_ny` | New York date. |
| `iso_weekday` | ISO weekday, 1 = Monday ... 7 = Sunday. |
| `hour_of_day` | Hour of day, 0-23. |
| `is_weekend` | Saturday or Sunday. |

### `intermediate.int_trips__network_hourly`

One row = one New York local hour of the history with the number of valid trips started in the whole network (zero included).

| Column | Description |
|---|---|
| `hour_start_ny` | Start of the hour, New York local time. |
| `date_ny` | New York date. |
| `iso_weekday` | ISO weekday. |
| `hour_of_day` | Hour of day. |
| `is_weekend` | Saturday or Sunday. |
| `departures` | Trips started in the hour. |

### `intermediate.int_demand__station_weekday_hour`

One row = one station, ISO weekday and hour of day (all 168 combinations per station). avg_departures = total departures / days of that weekday since the station's first trip; same for arrivals; avg_net_flow = avg_arrivals - avg_departures.

| Column | Description |
|---|---|
| `station_key` | dim_station key. |
| `iso_weekday` | ISO weekday, 1 = Monday. |
| `hour_of_day` | Hour of day, 0-23. |
| `days_observed` | Number of dates of that weekday between the station's first trip and the end of the history. |
| `total_departures` | Departures summed over those dates and hour. |
| `total_arrivals` | Arrivals summed over those dates and hour. |
| `avg_departures` | Average departures in that weekday and hour. |
| `avg_arrivals` | Average arrivals in that weekday and hour. |
| `avg_net_flow` | avg_arrivals - avg_departures. |

### `intermediate.int_weather__hourly_classes`

One row = one New York local hour of weather, classified rainy (precipitation >= var rainy_hour_min_precip_mm), dry (<= var dry_hour_max_precip_mm) or light, with rain onset (rainy hour after a dry hour) and pre-onset (the dry hour before an onset) flags.

| Column | Description |
|---|---|
| `hour_start_ny` | Start of the hour, New York local time. |
| `temperature_c` | Temperature, degrees Celsius. |
| `precipitation_mm` | Precipitation in the hour, mm. |
| `rain_mm` | Rain in the hour, mm. |
| `snowfall_cm` | Snowfall in the hour, cm. |
| `wind_speed_kmh` | Wind speed, km/h. |
| `weather_code` | WMO weather code. |
| `weather_source` | archive or forecast. |
| `is_forecast` | Value is a forecast for a future hour. |
| `fetched_at_utc` | Fetch time of the value, UTC. |
| `weather_class` | rainy, dry or light. |
| `is_rain_onset` | Rainy hour directly after a dry hour. |
| `is_pre_onset` | Dry hour directly before a rainy hour. |

### `intermediate.int_pricing__average_fare`

One row = the average price of one rental used to value lost rentals: e-bike share x (unlock + per-minute x median e-bike minutes) + (1 - e-bike share) x classic fare. E-bike prices from the GBFS pricing feed; the classic fare is the var classic_single_ride_fare_usd because the feed does not publish it.

| Column | Description |
|---|---|
| `ebike_unlock_usd` | Unlock price of the EBIKE_SINGLE_RIDE plan (GBFS). |
| `ebike_per_minute_usd` | Per-minute price (GBFS description, or var fallback). |
| `per_minute_from_feed` | True if the per-minute price was read from the feed. |
| `ebike_trip_share` | Share of historical trips made on e-bikes. |
| `median_ebike_minutes` | Median e-bike trip duration in the history, minutes. |
| `classic_fare_usd` | Classic single-ride fare (assumption, var). |
| `ebike_fare_usd` | Price of a median e-bike trip. |
| `average_fare_usd` | Weighted average price of one rental. |
| `ebike_price_from_feed` | True if the e-bike plan was found in the GBFS pricing feed. |

## Marts

### `marts.mart_actions__lost_trips_hourly`

One row = one New York station and one New York hour of today (the date of the latest snapshot). lost_rentals = expected departures (station, weekday, hour) x empty_minutes / 60; blocked_returns = expected arrivals x full_minutes / 60; revenue_at_risk_usd = lost_rentals x average fare. Expected values come from the January to October 2026 history.

| Column | Description |
|---|---|
| `station_key` | dim_station key. |
| `station_name` | Station name. |
| `hour_start_ny` | Start of the hour, New York time. |
| `hour_of_day` | Hour of day. |
| `observed_minutes` | Minutes of the hour covered by snapshots. |
| `empty_minutes` | Minutes the station was empty in the hour. |
| `full_minutes` | Minutes the station was full in the hour. |
| `expected_departures` | Usual departures for this station, weekday and hour. |
| `expected_arrivals` | Usual arrivals for this station, weekday and hour. |
| `has_history` | False for stations with no trip history (new stations); their losses count as 0. |
| `lost_rentals` | Estimated rentals lost while empty. |
| `blocked_returns` | Estimated returns blocked while full. |
| `revenue_at_risk_usd` | lost_rentals x average fare, USD. |

### `marts.mart_actions__lost_trips_station_today`

One row = one New York station with today's totals from mart_actions__lost_trips_hourly. lost_trips = lost_rentals + blocked_returns; lost_trips_rank = rank by lost_trips (1 = most costly).

| Column | Description |
|---|---|
| `station_key` | dim_station key. |
| `station_name` | Station name. |
| `latitude` | Latitude. |
| `longitude` | Longitude. |
| `empty_minutes` | Minutes empty today. |
| `full_minutes` | Minutes full today. |
| `lost_rentals` | Estimated lost rentals today. |
| `blocked_returns` | Estimated blocked returns today. |
| `lost_trips` | lost_rentals + blocked_returns. |
| `revenue_at_risk_usd` | Revenue at risk today, USD. |
| `has_history` | Station has trip history to estimate demand. |
| `lost_trips_rank` | Rank by lost_trips, 1 = most costly. |

### `marts.mart_actions__revenue_at_risk_today`

One row = today's network totals: lost rentals, blocked returns and revenue at risk (= lost rentals x average fare), with every fare input and whether it came from the GBFS pricing feed or from a var.

| Column | Description |
|---|---|
| `date_ny` | Today's New York date. |
| `first_hour_ny` | First hour of today with snapshots. |
| `last_hour_ny` | Last hour of today with snapshots. |
| `lost_rentals` | Estimated lost rentals today. |
| `blocked_returns` | Estimated blocked returns today. |
| `revenue_at_risk_usd` | Revenue at risk today, USD (upper bound, see int_pricing__average_fare). |
| `stations_affected` | Stations empty or full at some point today. |
| `average_fare_usd` | Average fare used. |
| `ebike_fare_usd` | Price of a median e-bike trip. |
| `ebike_unlock_usd` | E-bike unlock price from GBFS. |
| `ebike_per_minute_usd` | E-bike per-minute price. |
| `median_ebike_minutes` | Median e-bike trip duration, minutes. |
| `classic_fare_usd` | Classic fare (assumption, var classic_single_ride_fare_usd). |
| `ebike_trip_share` | Share of trips on e-bikes in the history. |
| `ebike_price_from_feed` | E-bike plan found in the GBFS pricing feed. |
| `per_minute_from_feed` | Per-minute price read from the feed. |

### `marts.mart_actions__rebalancing_moves`

One row = one suggested truck move from a nearly full donor to a nearly empty receiver, from the latest snapshot. Donor: fill_ratio >= var donor_min_fill_ratio; receiver: fill_ratio <= var receiver_max_fill_ratio; each receiver is paired with its nearest donor within var rebalancing_max_distance_m; bikes_to_move brings the receiver to var rebalancing_target_fill_ratio without taking the donor below it. priority_rank orders moves by the receiver's expected departures in the next hour.

| Column | Description |
|---|---|
| `donor_station_key` | dim_station key of the donor. |
| `donor_station_name` | Donor station name. |
| `donor_latitude` | Donor latitude. |
| `donor_longitude` | Donor longitude. |
| `donor_fill_ratio` | Donor fill ratio now. |
| `receiver_station_key` | dim_station key of the receiver. |
| `receiver_station_name` | Receiver station name. |
| `receiver_latitude` | Receiver latitude. |
| `receiver_longitude` | Receiver longitude. |
| `receiver_fill_ratio` | Receiver fill ratio now. |
| `distance_m` | Haversine distance donor-receiver, metres. |
| `bikes_to_move` | Bikes to take from the donor to the receiver. |
| `expected_departures_next_hour` | Receiver's usual departures in the next hour (history). |
| `priority_rank` | 1 = most urgent move. |

### `marts.mart_actions__chronic_stations`

One row = one New York station observed since collection started. empty_share = time empty / observed active time; full_share = time full / observed active time; problem_share = empty_share + full_share.

| Column | Description |
|---|---|
| `station_key` | dim_station key. |
| `station_name` | Station name. |
| `latitude` | Latitude. |
| `longitude` | Longitude. |
| `observed_since_utc` | First snapshot of the station, UTC. |
| `observed_active_hours` | Hours observed while not inactive. |
| `empty_hours` | Hours observed empty. |
| `full_hours` | Hours observed full. |
| `empty_share` | Share of active time empty. |
| `full_share` | Share of active time full. |
| `problem_share` | Share of active time empty or full. |

### `marts.mart_actions__lost_trips_network_hourly`

One row = one New York hour of today with the network totals of mart_actions__lost_trips_hourly.

| Column | Description |
|---|---|
| `hour_start_ny` | Start of the hour, New York time. |
| `lost_rentals` | Estimated lost rentals in the hour. |
| `blocked_returns` | Estimated blocked returns in the hour. |
| `revenue_at_risk_usd` | Revenue at risk in the hour, USD. |
| `stations_empty_some_time` | Stations empty at some point in the hour. |
| `stations_full_some_time` | Stations full at some point in the hour. |

### `marts.dim_station`

One row = one New York station. station_origin = gbfs for stations seen in the live feed since collection started (key = GBFS station_id); trips_only for station numbers in the trip history that match no GBFS station (key = 'trip:<number>'). This is the table that links the three sources: GBFS snapshots by station_id, trips through int_trips__station_match (trip station number = GBFS short_name, then name, then position).

| Column | Description |
|---|---|
| `station_key` | Station key used by every fact and mart. |
| `gbfs_station_id` | GBFS station_id; null for trips_only stations. |
| `short_name` | Public station number (GBFS short_name, or the trip number for trips_only stations). |
| `station_name` | Station name. |
| `latitude` | Latitude. |
| `longitude` | Longitude. |
| `capacity` | Number of docks (GBFS); null for trips_only stations. |
| `region_name` | GBFS region name. |
| `station_origin` | gbfs or trips_only. |
| `trip_station_ids` | Trip station numbers linked to this station, comma separated. |
| `first_snapshot_at_utc` | First collected status snapshot of the station, UTC. |
| `last_snapshot_at_utc` | Latest collected status snapshot of the station, UTC. |

### `marts.fct_station_status`

One row = one New York station in one station_status snapshot (about one per minute). Adds represented_seconds (time until the next snapshot, capped at var snapshot_max_interval_seconds; 0 for the latest), state_run_number (gaps and islands: increases each time the state changes) and bikes_dropped (fall in rentable bikes since the previous snapshot, used to estimate departures). Times: *_utc in UTC, *_ny in New York local time.

| Column | Description |
|---|---|
| `station_key` | dim_station key (GBFS station_id). |
| `snapshot_at_utc` | Snapshot time (feed last_updated), UTC. |
| `snapshot_at_ny` | Snapshot time, New York local time. |
| `snapshot_hour_ny` | Start of the New York hour containing the snapshot. |
| `last_reported_at_utc` | When the station last reported, UTC; null for placeholder values. |
| `num_bikes_available` | Rentable bikes. |
| `num_ebikes_available` | Rentable e-bikes. |
| `num_classic_bikes_available` | Rentable classic bikes. |
| `num_bikes_disabled` | Docked bikes that cannot be rented. |
| `num_docks_available` | Free docks. |
| `num_docks_disabled` | Docks out of order. |
| `is_installed` | Station installed. |
| `is_renting` | Station allows rentals. |
| `is_returning` | Station accepts returns. |
| `station_state` | inactive, empty, full or ok (definition in stg_gbfs__station_status). |
| `represented_seconds` | Seconds this snapshot stands for. |
| `is_first_snapshot` | First collected snapshot of the station (its state may have started earlier). |
| `state_run_number` | Number of the uninterrupted run of identical states this snapshot belongs to. |
| `bikes_dropped` | Fall in rentable bikes since the previous snapshot; 0 if it rose or after a collection gap. |

### `marts.fct_trips`

One row = one valid Citi Bike trip (January to October 2026), New York only. Rejected rows are counted in mart_quality__trip_rejections. Times are New York local time, as published. start/end_station_key link to dim_station.

| Column | Description |
|---|---|
| `ride_id` | Trip identifier. |
| `rideable_type` | classic_bike or electric_bike. |
| `member_casual` | member or casual. |
| `started_at_ny` | Trip start, New York local time. |
| `ended_at_ny` | Trip end, New York local time. |
| `start_date_ny` | New York date of the start. |
| `start_hour_ny` | Start of the New York hour of the start. |
| `start_hour_of_day` | Hour of day of the start, 0-23. |
| `start_iso_weekday` | ISO weekday of the start, 1 = Monday. |
| `is_weekend` | Trip started on Saturday or Sunday. |
| `start_month` | Month of the start, YYYY-MM. |
| `duration_seconds` | Duration in seconds. |
| `duration_minutes` | Duration in minutes. |
| `start_station_id` | Start station number as published. |
| `end_station_id` | End station number as published. |
| `start_station_key` | dim_station key of the start station. |
| `end_station_key` | dim_station key of the end station. |
| `is_round_trip` | Start and end station are the same. |
| `source_month` | Month file the trip comes from. |

### `marts.mart_demand__station_weekday_hour`

One row = one station, ISO weekday (1 = Monday) and hour of day. avg_departures = departures in that weekday-hour / number of such weekdays since the station's first trip (hours with no trip count as zero); avg_arrivals likewise; avg_net_flow = avg_arrivals - avg_departures (positive: the station fills up).

| Column | Description |
|---|---|
| `station_key` | dim_station key. |
| `station_name` | Station name (from trips). |
| `latitude` | Latitude (from trips). |
| `longitude` | Longitude (from trips). |
| `iso_weekday` | ISO weekday, 1 = Monday. |
| `hour_of_day` | Hour of day, 0-23. |
| `days_observed` | Dates of that weekday in the station's history. |
| `avg_departures` | Average departures. |
| `avg_arrivals` | Average arrivals. |
| `avg_net_flow` | avg_arrivals - avg_departures. |

### `marts.mart_demand__top_routes`

One row = one start-end station pair among the var top_routes_limit busiest over the history, round trips excluded.

| Column | Description |
|---|---|
| `start_station_key` | dim_station key of the start. |
| `start_station_name` | Start station name. |
| `start_latitude` | Start latitude. |
| `start_longitude` | Start longitude. |
| `end_station_key` | dim_station key of the end. |
| `end_station_name` | End station name. |
| `end_latitude` | End latitude. |
| `end_longitude` | End longitude. |
| `trips` | Valid trips on the route. |
| `median_duration_minutes` | Median trip duration on the route. |
| `member_share` | Share of trips by members. |
| `ebike_share` | Share of trips on e-bikes. |
| `route_rank` | 1 = busiest route. |

### `marts.mart_demand__weather_impact`

One row = one hour of day and day type (weekday / weekend). Compares average network departures in dry hours and in rainy hours of that same cell: rainy_to_dry_ratio = avg_trips_rainy / avg_trips_dry.

| Column | Description |
|---|---|
| `hour_of_day` | Hour of day, 0-23. |
| `day_type` | weekday or weekend. |
| `dry_hours` | Dry hours in the history for this cell. |
| `rainy_hours` | Rainy hours in the history for this cell. |
| `avg_trips_dry` | Average network departures in dry hours. |
| `avg_trips_rainy` | Average network departures in rainy hours. |
| `rainy_to_dry_ratio` | avg_trips_rainy / avg_trips_dry. |

### `marts.mart_demand__weather_impact_summary`

One row = the network-wide rain effect. expected_trips_if_dry sums, over every rainy hour, the dry-hour average of the same hour of day and day type; rainy_to_dry_ratio = trips_in_rainy_hours / expected_trips_if_dry.

| Column | Description |
|---|---|
| `rainy_hours` | Rainy hours in the trip history. |
| `trips_in_rainy_hours` | Trips started during rainy hours. |
| `expected_trips_if_dry` | Trips expected in those hours had they been dry. |
| `rainy_to_dry_ratio` | trips_in_rainy_hours / expected_trips_if_dry. |
| `rainy_hour_min_precip_mm` | Threshold used for a rainy hour (var). |
| `dry_hour_max_precip_mm` | Threshold used for a dry hour (var). |

### `marts.mart_demand__station_profiles`

One row = one station with departures in the history, classified commuter, leisure, mixed or insufficient_data from weekday_peak_share, weekend_share and casual_share (thresholds are vars, see the model SQL).

| Column | Description |
|---|---|
| `station_key` | dim_station key. |
| `station_name` | Station name (from trips). |
| `latitude` | Latitude. |
| `longitude` | Longitude. |
| `departures` | Valid departures in the history. |
| `weekday_peak_share` | Share of departures on weekdays during var weekday_peak_hours. |
| `weekend_share` | Share of departures on Saturday or Sunday. |
| `casual_share` | Share of departures by casual riders. |
| `profile` | commuter, leisure, mixed or insufficient_data. |

### `marts.mart_demand__network_weekday_hour`

One row = one ISO weekday and hour of day for the whole network. avg_departures = departures in that weekday-hour / number of such weekdays in the history.

| Column | Description |
|---|---|
| `iso_weekday` | ISO weekday, 1 = Monday. |
| `hour_of_day` | Hour of day, 0-23. |
| `days_observed` | Dates of that weekday in the history. |
| `avg_departures` | Average network departures. |

### `marts.mart_live__station_current`

One row = one New York station at the latest snapshot, with its state and time in that state. minutes_in_state = latest snapshot - first snapshot of the current uninterrupted state. is_duration_lower_bound = the state already held at the station's first collected snapshot, so the real duration is at least that long. fill_ratio = rentable bikes / (rentable bikes + free docks).

| Column | Description |
|---|---|
| `station_key` | dim_station key. |
| `short_name` | Public station number. |
| `station_name` | Station name. |
| `latitude` | Latitude. |
| `longitude` | Longitude. |
| `capacity` | Docks (GBFS capacity). |
| `station_state` | inactive, empty, full or ok. |
| `num_bikes_available` | Rentable bikes. |
| `num_ebikes_available` | Rentable e-bikes. |
| `num_classic_bikes_available` | Rentable classic bikes. |
| `num_bikes_disabled` | Disabled bikes. |
| `num_docks_available` | Free docks. |
| `num_docks_disabled` | Disabled docks. |
| `fill_ratio` | Rentable bikes / (rentable bikes + free docks); null when both are 0. |
| `state_since_utc` | First snapshot of the current state, UTC. |
| `state_since_ny` | First snapshot of the current state, New York time. |
| `minutes_in_state` | Minutes in the current state up to the latest snapshot. |
| `is_duration_lower_bound` | True when the state started before collection began ("at least"). |
| `last_reported_at_utc` | Last station report, UTC. |
| `minutes_since_last_report` | Minutes between the last report and the snapshot. |
| `is_report_stale` | Last report older than var stale_last_reported_minutes, or missing. |
| `as_of_utc` | Time of the latest snapshot, UTC. |
| `as_of_ny` | Time of the latest snapshot, New York time. |

### `marts.mart_live__network_status`

One row = the whole network at the latest snapshot. share_out_of_service = (empty_stations + full_stations) / active_stations, where active means not inactive. bikes_docked = rentable + disabled bikes; ebike_share_of_available = rentable e-bikes / rentable bikes.

| Column | Description |
|---|---|
| `as_of_utc` | Snapshot time, UTC. |
| `as_of_ny` | Snapshot time, New York time. |
| `stations_reporting` | New York stations in the snapshot. |
| `active_stations` | Stations installed and renting or returning, with a usable bike or dock. |
| `empty_stations` | Renting stations with no bike available. |
| `full_stations` | Returning stations with no free dock. |
| `inactive_stations` | Stations out of service for other reasons. |
| `share_out_of_service` | (empty + full) / active stations. |
| `bikes_available` | Rentable bikes. |
| `ebikes_available` | Rentable e-bikes. |
| `classic_bikes_available` | Rentable classic bikes. |
| `bikes_docked` | Rentable + disabled bikes at stations. |
| `ebike_share_of_available` | Rentable e-bikes / rentable bikes. |
| `bikes_disabled` | Disabled bikes at stations. |
| `docks_available` | Free docks. |
| `docks_disabled` | Docks out of order. |
| `stations_report_stale` | Stations whose last report is stale. |

### `marts.mart_meta__kpi_parameters`

One row = one dbt var used as a KPI threshold or assumption, with its current value.

| Column | Description |
|---|---|
| `parameter` | dbt var name. |
| `value` | Current value, as text. |
| `description` | What the parameter controls. |

### `marts.mart_quality__freshness`

One row = one source (GBFS status, GBFS information, weather forecast, weather archive, trip history) with its newest data time and age at build time. is_late = age above max_expected_age_minutes (no threshold for the monthly trip batch).

| Column | Description |
|---|---|
| `source` | Source name. |
| `latest_data_at_utc` | Newest data time, UTC. Tested: the GBFS station_status snapshot must be younger than var gbfs_max_staleness_minutes, otherwise the build fails (and the Grafana alert on failed tests fires). |
| `latest_data_at_ny` | Newest data time, New York time. |
| `age_minutes` | Minutes between the newest data and the build. |
| `max_expected_age_minutes` | Age above which the source is late. |
| `is_late` | Source is older than expected. |
| `measured_on` | Which timestamp the freshness is measured on. |
| `checked_at_utc` | Build time, UTC. |

### `marts.mart_quality__collection_gaps`

One row = one interruption of station_status collection: consecutive snapshots more than var collection_gap_minutes apart.

| Column | Description |
|---|---|
| `gap_start_utc` | Last snapshot before the gap, UTC. |
| `gap_end_utc` | First snapshot after the gap, UTC. |
| `gap_start_ny` | Gap start, New York time. |
| `gap_end_ny` | Gap end, New York time. |
| `gap_minutes` | Gap length in minutes. |

### `marts.mart_quality__station_match`

One row = one station matching method (short_name, name, nearest_coordinates, unmatched) with the trip station numbers and trip ends it covers. share_of_trip_ends is the trip-weighted match rate.

| Column | Description |
|---|---|
| `match_method` | How trip numbers were linked to GBFS. |
| `trip_stations` | Trip station numbers matched this way. |
| `trip_ends` | Trip starts plus ends at those numbers. |
| `share_of_stations` | Share of trip station numbers. |
| `share_of_trip_ends` | Share of trip starts plus ends. |
| `median_distance_m` | Median distance between trip and GBFS positions, metres. |
| `max_distance_m` | Largest such distance, metres. |

### `marts.mart_quality__trip_rejections`

One row = one outcome of trip validation (valid or a reject reason), plus csv_parse_error for lines the CSV reader could not read. share_of_rows = trip_rows / all rows.

| Column | Description |
|---|---|
| `outcome` | valid, a reject reason, or csv_parse_error. |
| `trip_rows` | Rows with this outcome. |
| `share_of_rows` | Share of all trip rows. |

### `marts.mart_quality__stale_stations`

One row = one station in the latest snapshot whose last report is older than var stale_last_reported_minutes or missing.

| Column | Description |
|---|---|
| `station_key` | dim_station key. |
| `station_name` | Station name. |
| `station_state` | State in the latest snapshot. |
| `last_reported_at_utc` | Last report, UTC. |
| `last_reported_at_ny` | Last report, New York time. |
| `minutes_since_last_report` | Minutes between the last report and the snapshot. |
| `as_of_utc` | Latest snapshot, UTC. |
| `as_of_ny` | Latest snapshot, New York time. |

### `marts.mart_rain__onset_uplift_station`

One row = one station with its pre-rain uplift over all rain onsets of the history (onset = rainy hour after a dry hour). uplift = sum of arrivals in the dry hour before each onset / sum of the station's usual arrivals for those weekdays and hours. is_uplift_reliable = expected_arrivals >= var rain_uplift_min_expected_arrivals.

| Column | Description |
|---|---|
| `station_key` | dim_station key. |
| `station_name` | Station name (from trips). |
| `latitude` | Latitude. |
| `longitude` | Longitude. |
| `onsets_observed` | Rain onsets after the station's first trip. |
| `actual_arrivals` | Arrivals in pre-onset hours. |
| `expected_arrivals` | Usual arrivals for the same weekdays and hours. |
| `uplift` | actual_arrivals / expected_arrivals. |
| `is_uplift_reliable` | Enough expected arrivals for the station's own uplift to be used. |

### `marts.mart_rain__onset_events`

One row = one rain onset in the trip history, with network arrivals in the dry hour before it against the usual arrivals for that weekday and hour. network_uplift = actual_arrivals / expected_arrivals.

| Column | Description |
|---|---|
| `pre_onset_hour_ny` | The dry hour before the onset, New York time. |
| `onset_hour_ny` | First rainy hour, New York time. |
| `onset_precipitation_mm` | Precipitation in the onset hour, mm. |
| `is_weekend` | Pre-onset hour on Saturday or Sunday. |
| `actual_arrivals` | Network arrivals in the pre-onset hour. |
| `expected_arrivals` | Usual network arrivals for that weekday and hour. |
| `network_uplift` | actual_arrivals / expected_arrivals. |

### `marts.mart_rain__network_uplift`

One row = one day type (all, weekday, weekend). network_uplift = sum of actual arrivals in pre-onset hours / sum of usual arrivals; share_of_onsets_above_usual = share of onsets whose own uplift is above 1. Answers whether a pre-rain rush exists.

| Column | Description |
|---|---|
| `day_type` | all, weekday or weekend. |
| `onsets` | Rain onsets in the history. |
| `actual_arrivals` | Network arrivals in pre-onset hours. |
| `expected_arrivals` | Usual network arrivals for those hours. |
| `network_uplift` | actual_arrivals / expected_arrivals. |
| `share_of_onsets_above_usual` | Share of onsets with more arrivals than usual. |

### `marts.mart_rain__forecast_outlook`

One row = one New York hour from the current hour to var rain_alert_horizon_hours ahead, with precipitation, weather class and the rain onset flag. Current hour = hour of the latest GBFS snapshot.

| Column | Description |
|---|---|
| `hour_start_ny` | Start of the hour, New York time. |
| `precipitation_mm` | Precipitation, mm. |
| `rain_mm` | Rain, mm. |
| `snowfall_cm` | Snowfall, cm. |
| `temperature_c` | Temperature, degrees Celsius. |
| `weather_code` | WMO weather code. |
| `weather_class` | rainy, dry or light. |
| `is_rain_onset` | Rainy hour after a dry hour. |
| `is_forecast` | Value is a forecast. |
| `weather_source` | archive or forecast. |
| `as_of_ny` | Latest GBFS snapshot, New York time. |

### `marts.mart_rain__alert_stations`

One row = one station to free up before the next forecast rain onset; empty when no onset is forecast within var rain_alert_horizon_hours. Listed when fill_ratio >= var rain_alert_min_fill_ratio and uplift_used > 1. expected_extra_arrivals = expected_arrivals x (uplift_used - 1); docks_to_free = max(0, ceil(expected_arrivals x uplift_used - free docks now)).

| Column | Description |
|---|---|
| `station_key` | dim_station key. |
| `station_name` | Station name. |
| `latitude` | Latitude. |
| `longitude` | Longitude. |
| `fill_ratio` | Fill ratio now. |
| `num_bikes_available` | Rentable bikes now. |
| `num_docks_available` | Free docks now. |
| `onset_hour_ny` | Forecast first rainy hour, New York time. |
| `pre_onset_hour_ny` | The hour before the onset (expected rush), New York time. |
| `uplift_used` | Station uplift if reliable, else network uplift. |
| `uplift_source` | station or network. |
| `expected_arrivals` | Usual arrivals in the pre-onset hour. |
| `as_of_ny` | Latest GBFS snapshot, New York time. |
| `expected_extra_arrivals` | Arrivals above usual expected before the rain. |
| `docks_to_free` | Bikes to remove so the expected arrivals find a dock. |

### `marts.mart_trends__monthly_usage`

One row = one calendar month of the trip history (month of trip start, New York time). mom_change = trips / previous month trips - 1; ebike_share, member_share and casual_share are shares of the month's trips; durations in minutes.

| Column | Description |
|---|---|
| `month` | YYYY-MM. |
| `trips` | Valid trips started in the month. |
| `mom_change` | Month-over-month change in trips; null for the first month. |
| `ebike_share` | Share of trips on e-bikes. |
| `member_share` | Share of trips by members. |
| `casual_share` | Share of trips by casual riders. |
| `avg_duration_minutes` | Mean trip duration, minutes. |
| `median_duration_minutes` | Median trip duration, minutes. |

### `marts.mart_trends__today_vs_usual`

One row = one New York hour of today with snapshots. estimated_departures = sum of falls in rentable bikes between consecutive snapshots of each station (a lower bound: a rental and a return within one minute cancel out; truck pick-ups count). usual_departures = mean network departures for that weekday and hour over the history, which ends in October 2026.

| Column | Description |
|---|---|
| `hour_start_ny` | Start of the hour, New York time. |
| `hour_of_day` | Hour of day. |
| `estimated_departures` | Departures estimated from the live feed (lower bound). |
| `usual_departures` | Average departures for this weekday and hour in the history. |
| `ratio_to_usual` | estimated_departures / usual_departures. |
| `snapshots_in_hour` | Snapshots collected in the hour (60 for a complete hour). |
| `is_complete_hour` | The hour has ended. |
| `history_last_date` | Last date of the trip history used for the usual values. |
| `as_of_ny` | Latest snapshot, New York time. |

## Raw (dbt sources)

### `raw.gbfs_station_status`

One row = one station in one collected station_status file (GBFS 1.1, polled every 60 s by the collector).

| Column | Description |
|---|---|
| `station_id` | GBFS station identifier (UUID or legacy number). |
| `num_bikes_available` | Bikes available to rent, classic and electric. |
| `num_ebikes_available` | Electric bikes available to rent (included in num_bikes_available). |
| `num_bikes_disabled` | Bikes docked but not rentable. |
| `num_docks_available` | Empty working docks. |
| `num_docks_disabled` | Docks out of order. |
| `is_installed` | 1 if the station is physically installed. |
| `is_renting` | 1 if the station allows rentals. |
| `is_returning` | 1 if the station accepts returns. |
| `last_reported` | Unix time the station last reported (placeholders around 1970 exist). |
| `feed_last_updated` | Unix time the whole feed was generated; identifies the snapshot. |
| `fetched_at_utc` | Time the collector fetched the file (from the file name), UTC. |
| `source_file` | File path below data/raw/gbfs. |
| `loaded_at` | Time the loader inserted the row. |

### `raw.gbfs_station_information`

One row = one station in one collected station_information file (every 30 min).

### `raw.gbfs_system_regions`

One row = one region in one collected system_regions file (every 6 h).

### `raw.gbfs_system_pricing_plans`

One row = one pricing plan in one collected system_pricing_plans file (daily).

### `raw.gbfs_loaded_files`

One row = one GBFS raw file loaded into the warehouse (load manifest).

### `raw.trips`

One row = one CSV line of the monthly Citi Bike trip files, all columns as text. Months are replaced as a whole on reload.

### `raw.trip_loads`

One row = one month loaded from the GCS bucket (load manifest, with CSV lines the parser rejected).

### `raw.weather_hourly`

One row = one hour in one Open-Meteo response (archive or forecast). `time_local` is New York local time as returned by the API.

### `raw.weather_loaded_files`

One row = one weather raw file loaded into the warehouse (load manifest).
