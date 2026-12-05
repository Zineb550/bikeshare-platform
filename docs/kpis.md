# KPI definitions

Every KPI is computed in a dbt mart. The dashboard only displays it. Thresholds are dbt
vars in `dbt/dbt_project.yml`. Their values are published in
`marts.mart_meta__kpi_parameters` and shown on the dashboard next to the numbers they
drive. To change one for a single run, use `dbt build --vars '{"name": value}'`. To
change it for good, edit `dbt_project.yml`.

## Shared definitions

| Term | Definition | Model |
|---|---|---|
| New York station | GBFS region name in `nyc_region_names` (NYC District, Bronx). When `region_id` is missing: short_name not starting with `JC` or `HB` | `stg_gbfs__station_information.is_nyc` |
| Snapshot | One `station_status` file. Its time is the feed's `last_updated`. Snapshots seen twice are deduplicated on `station_id + last_updated` | `stg_gbfs__station_status` |
| Station state | `inactive`: not installed, or neither renting nor returning, or no rentable bike and no free dock. `empty`: renting and 0 bikes available. `full`: returning and 0 docks available. `ok`: otherwise | `stg_gbfs__station_status.station_state` |
| Represented time | Seconds from a snapshot to the station's next one, capped at `snapshot_max_interval_seconds` (180). A longer gap is a collection outage, and the time beyond the cap is not attributed to any state. The latest snapshot represents up to the cap | `fct_station_status.represented_seconds` |
| State run | Consecutive snapshots of one station with the same state (gaps and islands). A collection gap longer than the cap breaks the run | `fct_station_status.state_run_number` |
| Fill ratio | bikes available / (bikes available + docks available). Null when both are 0 | `mart_live__station_current.fill_ratio` |
| Usual demand | For a station, ISO weekday and hour: trips started (departures) or ended (arrivals) there / number of such weekdays between the station's first trip and the end of the history. Hours without trips count as zero | `int_demand__station_weekday_hour` |
| Now | `last_updated` of the newest snapshot. Pages show it in New York time as "data as of" | `mart_live__network_status.as_of_ny` |
| Valid trip | Trip row with no reject reason (see data quality in the README) | `int_trips__validated`, `fct_trips` |

History used for the "usual" values: January to October 2026. Today is outside it
(December), so usual values mix seasons.

## Base KPIs

### Stations out of service right now
- Count of `empty` and of `full` stations at the latest snapshot.
- Share = (empty + full) / active stations, where active = state not `inactive`.
- Mart: `mart_live__network_status` (columns `empty_stations`, `full_stations`, `share_out_of_service`).

### Time in current state
- `minutes_in_state` = latest snapshot time - time of the first snapshot of the station's current run.
- `is_duration_lower_bound` is true when that run began at the station's first collected
  snapshot. The real start is earlier, so the dashboard shows "at least".
- Mart: `mart_live__station_current`. The longest-empty and longest-full lists sort it within each state.

### Fleet status
- Bikes docked = bikes available + bikes disabled, summed over active stations.
- E-bike share = e-bikes available / bikes available.
- Disabled bikes and disabled docks are summed.
- Mart: `mart_live__network_status`.

### Station map
- Every station at its GBFS position, coloured by state: empty orange, full blue, ok aqua, inactive gray.
- The colours were checked for colour-blind readers. The state is also in the tooltip and the legend.
- Mart: `mart_live__station_current`.

### Demand by station, weekday and hour
- Usual departures and arrivals.
- Net flow = arrivals - departures. Positive means the station fills up; negative means it empties.
- Marts: `mart_demand__station_weekday_hour`, network level `mart_demand__network_weekday_hour`.

### Busiest routes
- Valid trips per (start station, end station), round trips excluded.
- Top `top_routes_limit` (500), with the median duration.
- Mart: `mart_demand__top_routes`.

### Weather impact
- Hours are classed as rainy (precipitation >= `rainy_hour_min_precip_mm`, 0.5 mm), dry (<= `dry_hour_max_precip_mm`, 0.0 mm) or light rain (in between, not compared).
- For each hour of day and day type (weekday or weekend), the mart computes the mean network trips per hour in rainy and in dry hours.
- Summary ratio = trips in rainy hours / sum, over those rainy hours, of the dry-hour mean for the same hour of day and day type. This compares like with like.
- Marts: `mart_demand__weather_impact`, `mart_demand__weather_impact_summary`.
- Measured: rainy hours carry 56.9% of the trips of comparable dry hours.

### Lost trips today
For each station and New York hour of today, minutes empty and minutes full come from the
represented time. Snapshot intervals are split at hour boundaries, so a snapshot at 10:59
counts 1 minute in hour 10 and the rest in hour 11.

- Lost rentals = usual departures (station, weekday, hour) x minutes empty / 60.
- Blocked returns = usual arrivals x minutes full / 60.

Marts: `mart_actions__lost_trips_hourly` (station x hour),
`mart_actions__lost_trips_station_today` (station totals),
`mart_actions__lost_trips_network_hourly` (network by hour).

These are estimates. They assume demand while empty equals usual demand.

### Monthly usage
For each month: valid trips, month-over-month change (trips / previous month - 1), e-bike
share, member and casual shares, and mean and median duration.

Mart: `mart_trends__monthly_usage`.

### Today compared with a usual day
- Estimated departures today, per hour = sum over stations of the falls in bikes available between consecutive snapshots.
- This is a lower bound: a rental and a return in the same minute cancel out, and truck pick-ups count as departures.
- It is compared with the usual network departures for the weekday and hour.
- Mart: `mart_trends__today_vs_usual`.

### Data health
- Freshness: newest data per source vs its expected age (`mart_quality__freshness`).
- Collection gaps: intervals longer than `collection_gap_minutes` (3) between snapshots (`mart_quality__collection_gaps`).
- Stale stations: last report older than `stale_last_reported_minutes` (60) (`mart_quality__stale_stations`).
- Station match rate per method (`mart_quality__station_match`).
- Trip rows kept and rejected per reason (`mart_quality__trip_rejections`).

## Additional KPIs

### Rebalancing to-do list
- Donors: active stations with fill ratio >= `donor_min_fill_ratio` (0.85).
- Receivers: fill ratio <= `receiver_max_fill_ratio` (0.15).
- Each receiver is paired with its nearest donor within `rebalancing_max_distance_m` (1,500 m, haversine distance).
- Bikes to move = min(bikes the receiver needs to reach `rebalancing_target_fill_ratio` (0.5), bikes the donor has above 0.5 that are not yet given to a closer receiver).
- Priority = the receiver's usual departures in the next hour.
- Mart: `mart_actions__rebalancing_moves`.

### Revenue at risk today
- Revenue at risk = lost rentals today x average fare.
- Average fare = e-bike share x (unlock fee + per-minute price x median e-bike trip minutes) + classic share x classic fare.
- E-bike prices are read from GBFS `system_pricing_plans` ($4.99 unlock + $0.41 per minute at the time of writing).
- The feed has no classic plan, so the classic fare is the var `classic_single_ride_fare_usd` (4.99): an assumption, labelled on the dashboard.
- Upper bound: members pay a subscription, not per ride.
- Marts: `int_pricing__average_fare`, `mart_actions__revenue_at_risk_today`.

### Chronic problem stations
- Share of observed active time each station spent empty, full, or either, since collection started.
- Mart: `mart_actions__chronic_stations`.

### Commuter vs leisure profile
Stations with at least `profile_min_departures` (200) valid departures in the history get
a profile:

- weekday peak share = departures on weekdays at 7-9 h and 16-18 h / all departures;
- weekend share = weekend departures / all departures;
- casual share = casual riders' departures / all departures;
- `commuter` if weekday peak share >= 0.34 and casual share <= 0.16;
- `leisure` (when not commuter) if weekend share >= 0.29 or casual share >= 0.24;
- `mixed` otherwise. Stations below 200 departures are `insufficient_data`.

The thresholds are the quartiles of the January-October 2026 distribution. Result: 290
commuter, 902 leisure, 1,176 mixed, 46 insufficient data.

Mart: `mart_demand__station_profiles`.

## Pre-rain rush alert

- Rain onset: a dry hour followed by a rainy hour. Classes come from `int_weather__hourly_classes`, events from `mart_rain__onset_events`.
- Uplift: arrivals in the dry hour before an onset / usual arrivals for that weekday and hour.
  - Per station, summed over all onsets: `mart_rain__onset_uplift_station`.
  - For the network: `mart_rain__network_uplift`.
- Forecast: `mart_rain__forecast_outlook` holds the next onset in the forecast within `rain_alert_horizon_hours` (12 h).
- Alert stations (`mart_rain__alert_stations`): when an onset is forecast, the active stations with fill ratio >= `rain_alert_min_fill_ratio` (0.8) and uplift > 1.
  - The uplift used is the station's own when its expected arrivals over all onsets are at least `rain_uplift_min_expected_arrivals` (5). Otherwise it is the network uplift.
  - Expected extra arrivals = usual arrivals x (uplift - 1).
  - Docks to free = ceil(usual arrivals x uplift - free docks now).

### Result on the 2026 data

The network shows no rush before rain:

| Onsets | Count | Network uplift |
|---|---|---|
| all | 64 | 0.976 |
| weekday | 48 | 0.94 |
| weekend | 16 | 1.15 |

The weekend figure rests on 16 events and is not conclusive. Because the network uplift
is below 1, stations without enough history of their own are never flagged. The alert
lists only stations whose own history shows more arrivals before rain. The Rain alert
page states this result.
