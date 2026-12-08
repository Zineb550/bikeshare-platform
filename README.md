# Citi Bike operations data platform

A local data platform for the Citi Bike operations team in New York City. Trucks
move bikes between stations: some stations run out of bikes, others fill up so
riders cannot return. This platform collects the live station feed, the trip
history and the weather, organises them in a layered DuckDB warehouse with dbt,
and answers the team's questions in a Streamlit dashboard. The whole platform,
including its monitoring, runs locally with one Docker Compose command.

Scope: New York City only. Jersey City and Hoboken stations, which appear in the
same feeds, are excluded.

Contents: [Architecture](#architecture) · [Quick start](#quick-start) ·
[Services](#services-and-credentials) · [Data model](#data-model) ·
[KPIs](#kpis) · [Data quality](#data-quality) · [Monitoring](#monitoring-and-alerts) ·
[Operations](#operations) · [Repository layout](#repository-layout) ·
[Limitations](#known-limitations) · [One more week](#with-one-more-week)

## Architecture

```mermaid
flowchart LR
    subgraph Sources
        GBFS["GBFS live feed<br/>gbfs.citibikenyc.com"]
        GCS["Trip history<br/>GCS bucket, monthly zips"]
        OM["Open-Meteo<br/>archive + forecast"]
    end

    subgraph Collection
        COL["collector<br/>every 60 s"]
        RAW[("data/raw<br/>files as received")]
    end

    subgraph Scheduler["scheduler (only warehouse writer)"]
        LD["loaders<br/>gbfs, weather, trips, pricing"]
        DBT["dbt build<br/>staging, intermediate, marts, tests"]
        PUB["publish<br/>atomic swap"]
    end

    WH[("warehouse.duckdb<br/>raw, staging,<br/>intermediate, marts")]
    SRV[("serving.duckdb<br/>marts only")]
    APP["Streamlit dashboard<br/>read-only"]

    subgraph Monitoring
        PG[("Postgres<br/>ops schema")]
        PROM["Prometheus"]
        CAD["cAdvisor"]
        PGE["postgres-exporter"]
        LOKI["Loki"]
        PT["Promtail"]
        GRAF["Grafana<br/>dashboard + alerts"]
    end

    GBFS --> COL --> RAW
    GCS --> LD
    OM --> LD
    RAW --> LD --> WH
    WH --> DBT --> WH
    WH --> PUB --> SRV --> APP

    COL -. fetches .-> PG
    LD -. runs .-> PG
    DBT -. test results .-> PG
    COL -. metrics .-> PROM
    CAD --> PROM
    PGE --> PROM
    PT -- "logs/*.log" --> LOKI
    PG --> GRAF
    PROM --> GRAF
    LOKI --> GRAF
```

How data flows:

1. **Collector** (`collector/gbfs_collector.py`, Python standard library) polls
   `station_status` every `ttl` seconds (60 s), `station_information` every 30 min
   and `system_regions` every 6 h, and writes each response unchanged, gzipped, to
   `data/raw/gbfs/<feed>/dt=YYYY-MM-DD/<feed>_<YYYYMMDDTHHMMSSZ>.json.gz`. It skips
   writing when the feed's `last_updated` has not changed. It never touches the
   warehouse.
2. **Scheduler** (`scheduler/main.py`) is the only process that writes to the
   DuckDB warehouse (DuckDB allows one writer). Its jobs run one after another:
   - at startup: pricing fetch, weather load, trips load, GBFS load, full `dbt build`, publish, `dbt docs generate`;
   - every 5 minutes: GBFS load, `dbt build` of live models and their descendants, publish;
   - every hour (at :07): weather load, `dbt build` of weather models and their descendants, publish;
   - every day at 08:30 UTC (03:30 in New York in winter): pricing fetch, trips load (only new or changed months), GBFS load, full `dbt build`, publish, docs.

   A failed job is recorded and logged; the scheduler carries on with the next one.
3. **Loaders** add new raw files to the `raw` schema with `source_file` and
   `loaded_at`, keeping values as received (trip columns stay text).
4. **dbt** builds staging (typed, cleaned, deduplicated, New York only),
   intermediate and marts, and runs the data tests.
5. **Publish** copies the mart tables into a small `serving.duckdb`, written to a
   temporary file and renamed over the old one (retried while Windows holds a lock).
6. **Streamlit** reads only `serving.duckdb`, read-only, opening and closing a
   connection per query. It never reads raw files or the raw layer. Live pages
   refresh every 30 seconds.

Why each tool was chosen is in [docs/decisions.md](docs/decisions.md).

## Quick start

Requirements: Docker Desktop (Windows 11 with WSL2, macOS) or Docker Engine with
the Compose plugin (Linux); 8 GB of RAM minimum; free disk:

| Mode | Trip zips | Warehouse | Images | Total |
|---|---|---|---|---|
| Full (10 months, 40 million trips) | 6.6 GB | 12 GB | 3 GB | about 25 GB with margin |
| Quick (`TRIPS_MONTHS=2`) | 1.3 GB | 2 GB | 3 GB | about 7 GB |

On Windows, use Docker (section 2). The virtual environment (section 3) can be
blocked by Windows Smart App Control; it works on Linux and macOS.

### 1. Get the code and provide the configuration

The trip history is read from a Google Cloud Storage bucket with a service account
key. The key is never committed and never printed in logs.

Windows (PowerShell 5.1):

```powershell
git clone https://github.com/Zineb550/bikeshare-platform.git bikeshare-platform
cd bikeshare-platform
Copy-Item .env.example .env
# Put the service account key file in the repository folder as gcs-key.json
# (it is git-ignored), or point GOOGLE_APPLICATION_CREDENTIALS in .env to it.
notepad .env
```

Linux / macOS:

```bash
git clone https://github.com/Zineb550/bikeshare-platform.git bikeshare-platform
cd bikeshare-platform
cp .env.example .env
# copy the key to ./gcs-key.json, or edit GOOGLE_APPLICATION_CREDENTIALS in .env
```

In `.env`, check at least:

| Variable | Meaning |
|---|---|
| `TRIPS_BUCKET` | GCS bucket holding `YYYYMM-citibike-tripdata.zip` files |
| `GOOGLE_APPLICATION_CREDENTIALS` | path to the service account key file (default `./gcs-key.json`) |
| `DUCKDB_MEMORY_LIMIT` | DuckDB memory cap, default `4GB`. On an 8 GB laptop Docker Desktop gives WSL2 about 4 GB: set `2GB` and use quick mode. A full ten-month build at `2GB` failed here on `int_trips__station_ids` after 12 minutes (with other containers busy); at `4GB` it passes |
| `TRIPS_MONTHS` | empty = all months (full mode). `2` = only the two most recent months (quick mode, see below) |

### 2. Start the platform with Docker (recommended)

Same command on Windows, Linux and macOS:

```
docker compose up -d --build
```

**First start, full mode.** The scheduler downloads the ten monthly trip zips
(6.6 GB, about 16 minutes on the connection used here; zips already in
`data/raw/trips/zips` are not downloaded again), loads 40 million trip rows, then
runs the full dbt build (233 models and tests, about 10 minutes in Docker on a
4-core laptop). Count 30 to 40 minutes in total. Later restarts skip months
already loaded and take about 10 minutes (the full build only).

**Quick mode.** To see the whole platform in a few minutes, set `TRIPS_MONTHS=2`
in `.env` before the first start. Only the two most recent months are downloaded
and loaded. Every page and KPI works; "usual" demand, profiles, routes, monthly
trends and the rain analysis are then based on two months instead of ten.
Measured here: 5 minutes for loading the two months and the dbt build, plus the download of 1.3 GB (about 3 minutes here), so about 10 minutes from `docker compose up` to the first publish. To switch to full mode later, empty `TRIPS_MONTHS`
and run `docker compose up -d scheduler` (a plain restart does not reread `.env`): the missing months are loaded.

Follow the start with:

```
docker compose logs -f scheduler
```

**When the dashboard has data.** The live board needs the station table, which
matches trip station ids with GBFS stations, so it appears with the first publish,
after the trip load and the first full build (`published tables=...` in the
scheduler log). Until then every page shows "not available yet". After that, live
pages update every 5 minutes.

Stop with `docker compose down` (data is kept). `docker compose down -v` also
deletes the warehouse, Postgres, Prometheus, Loki and Grafana volumes; raw files
in `./data/raw` are kept.

### 3. Without Docker (Python virtual environment)

For the Python parts only (collector, loaders, scheduler, dbt, dashboard).
Postgres-based ops tracking is optional: leave `OPS_DB_URL` empty in `.env`, or
start only Postgres with `docker compose up -d postgres` and keep
`OPS_DB_URL=postgresql://ops:ops_password@localhost:5432/ops`.

Windows (PowerShell 5.1; one command per line, `&&` is not supported):

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python collector\gbfs_collector.py --out data/raw/gbfs
```

Then, in a second PowerShell window:

```powershell
.venv\Scripts\python -m scheduler.main
```

And in a third:

```powershell
.venv\Scripts\streamlit run app/streamlit_app.py
```

Linux / macOS:

```bash
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python collector/gbfs_collector.py --out data/raw/gbfs &
.venv/bin/python -m scheduler.main &
.venv/bin/streamlit run app/streamlit_app.py
```

Windows note: the venv may not start on Windows 11 with Smart App Control
enabled. Windows blocks the compiled pandas library
(`pandas/_libs/lib.cp312-win_amd64.pyd`, `ImportError: DLL load failed ...
application control policy`). This was reproduced on the development machine, in
and outside OneDrive. Use the Docker setup on Windows. The venv works on Linux and
macOS. See [Known limitations](#known-limitations).

## Services and credentials

| Service | URL | Credentials |
|---|---|---|
| Dashboard (Streamlit) | http://localhost:8501 | none |
| Grafana | http://localhost:3000 | `admin` / `admin` (`GRAFANA_ADMIN_USER`, `GRAFANA_ADMIN_PASSWORD`) |
| Prometheus | http://localhost:9090 | none |
| cAdvisor | http://localhost:8080 | none |
| Postgres (ops metadata) | `localhost:5432`, database `ops` | `ops` / `ops_password`; Grafana uses read-only `grafana_reader` |
| dbt docs | http://localhost:8081 once started (see [dbt documentation](#dbt-documentation)) | none |
| Collector metrics | inside the Compose network at `collector:9109` | none |
| Loki | inside the Compose network at `loki:3100` | none |

Change the default passwords in `.env` before exposing anything beyond localhost.

## Data model

Warehouse schemas, in `data/warehouse/bikeshare.duckdb` (venv) or the `warehouse` Docker volume:

| Layer | Schema | What it holds |
|---|---|---|
| raw | `raw` | data as received, plus `source_file` and `loaded_at`; load manifests |
| staging | `staging` | typed, cleaned, deduplicated, New York only (`stg_*`) |
| intermediate | `intermediate` | reusable building blocks (`int_*`) |
| marts | `marts` | facts, dimension and one set of marts per mission (`dim_*`, `fct_*`, `mart_*`) |

Main tables (every model and column is described in dbt; the full list is in
[docs/data_dictionary.md](docs/data_dictionary.md)):

| Table | One row = |
|---|---|
| `raw.gbfs_station_status` | one station in one collected `station_status` file |
| `raw.trips` | one line of a monthly trip CSV, all columns as text |
| `raw.weather_hourly` | one hour in one Open-Meteo response (archive or forecast) |
| `staging.stg_gbfs__station_status` | one New York station in one feed snapshot (`station_id` + feed `last_updated`) |
| `staging.stg_trips__trips` | one trip CSV line, typed |
| `staging.stg_weather__hourly` | one New York local hour of weather (archive preferred over forecast) |
| `marts.dim_station` | one New York station (GBFS station, or trip-only station number) |
| `marts.fct_station_status` | one New York station in one snapshot, with the time the snapshot stands for and its state run |
| `marts.fct_trips` | one valid trip, January to October 2026 |

### How the three sources link

**Stations.** `dim_station.station_key` is the key every fact and mart uses.
- GBFS snapshots carry `station_id`, which is the key directly.
- Trip files identify stations by a number such as `6560.01`. That number is the
  GBFS `short_name`, not the GBFS `station_id`. This was checked on the real
  data: 98.0% of trip starts and ends match a GBFS `short_name`, at a median
  distance of 0 m between the trip coordinates and the GBFS position.
- Numbers that do not match (stations closed, moved or renumbered before
  collection started) fall back to the same normalised station name (0.7% of
  trip ends), then to the nearest GBFS station within 150 m (1.0%). That brings
  the match to 99.76% of trip ends.
- The 18 numbers still unmatched (0.24% of trip ends) become their own stations
  `trip:<number>` in `dim_station`, so every trip still links.
- The match table is `intermediate.int_trips__station_match`; the match rate per
  method is on the Data quality page.

**Time.**
- GBFS timestamps are Unix times, stored as UTC (`*_utc` columns) and converted to
  New York local time (`*_ny`) for analysis.
- Trip times are published in New York local time and kept as such
  (`started_at_ny`).
- Weather is requested with `timezone=America/New_York`, so `hour_start_ny`
  uses the same clock as trips.
- Joins use the New York hour (`date_trunc('hour', ...)`), ISO weekday
  (1 = Monday) and hour of day. Every DuckDB session runs in UTC, so results do
  not depend on the host machine's time zone.

**New York scope.** A GBFS station is in New York when its region name is in
var `nyc_region_names` (`NYC District`, `Bronx`). When `region_id` is missing,
the short_name decides: Jersey City numbers start with `JC`, Hoboken with `HB`.
Trips touching those stations are rejected as `outside_nyc`.

## KPIs

Every KPI is computed in a dbt mart (`dbt/models/marts/`); the dashboard only
displays them. Thresholds are dbt vars in `dbt/dbt_project.yml`. Their current
values are published in `mart_meta__kpi_parameters` and shown on the dashboard
next to the numbers they drive. Formulas in short below; full definitions in
[docs/kpis.md](docs/kpis.md) and in each model's description.

Shared definitions:
- **Station state per snapshot** (`stg_gbfs__station_status`):
  - `inactive`: not installed, or neither renting nor returning, or no rentable bike and no free dock;
  - `empty`: renting and 0 bikes available;
  - `full`: returning and 0 docks available;
  - `ok`: otherwise.
- **Represented time** of a snapshot: seconds until the station's next snapshot,
  capped at 180 s. A longer gap means the collector was down and the state is unknown.
- **Fill ratio** = bikes available / (bikes available + docks available).
- **Usual demand** (`int_demand__station_weekday_hour`): departures (or arrivals)
  in a weekday and hour / number of such weekdays since the station's first trip.
  Hours without any trip count as zero.
- **"Now"** is the time of the latest GBFS snapshot. Every page shows it as
  "data as of", in New York time.

### Base KPIs

| KPI | Mart | Formula |
|---|---|---|
| Stations out of service now | `mart_live__network_status` | empty and full counts at the latest snapshot; share = (empty + full) / active stations (active = not inactive) |
| Time in current state | `mart_live__station_current` | latest snapshot - first snapshot of the current uninterrupted run of the same state (gaps and islands on `fct_station_status.state_run_number`); `is_duration_lower_bound` when the run started at the station's first collected snapshot ("at least") |
| Longest-empty / longest-full | `mart_live__station_current` | stations sorted by `minutes_in_state` within each state |
| Fleet status | `mart_live__network_status` | bikes docked = available + disabled bikes; e-bike share = e-bikes available / bikes available; disabled bikes and docks summed |
| Station map | `mart_live__station_current` | stations coloured by state |
| Demand per station x weekday x hour | `mart_demand__station_weekday_hour` | average departures, arrivals, net flow = arrivals - departures (usual demand definition) |
| Busiest routes | `mart_demand__top_routes` | trips per (start, end) pair, round trips excluded, top 500 |
| Weather impact | `mart_demand__weather_impact`, `..._summary` | average network trips per hour in rainy vs dry hours of the same hour of day and day type; summary ratio = trips in rainy hours / sum of the matching dry-hour averages |
| Lost trips today | `mart_actions__lost_trips_hourly`, `..._station_today`, `..._network_hourly` | per station and hour: lost rentals = usual departures x empty minutes / 60; blocked returns = usual arrivals x full minutes / 60 (snapshot time split at hour boundaries) |
| Monthly usage | `mart_trends__monthly_usage` | trips per month, month-over-month change = trips / previous month - 1, e-bike share, member / casual share, mean and median duration |
| Today vs a usual day | `mart_trends__today_vs_usual` | estimated departures = sum over stations of falls in available bikes between consecutive snapshots (a lower bound; truck pick-ups count) vs mean departures for the weekday and hour in the history, which ends in October 2026 |
| Data health | `mart_quality__*` | freshness per source, collection gaps over 3 minutes, station match rate, trip rows rejected per reason |

### Additional KPIs

| KPI | Mart | Formula |
|---|---|---|
| Rebalancing to-do list | `mart_actions__rebalancing_moves` | donors: fill ratio >= 0.85; receivers: fill ratio <= 0.15; each receiver paired with its nearest donor within 1,500 m (haversine); bikes to move = min(receiver's deficit to a 0.5 fill ratio, donor's remaining surplus above 0.5); priority = receiver's usual departures in the next hour |
| Revenue at risk today | `mart_actions__revenue_at_risk_today` | lost rentals x average fare. Average fare = e-bike share x (unlock + per-minute x median e-bike trip minutes) + classic share x classic fare. E-bike prices come from the GBFS `system_pricing_plans` feed ($4.99 + $0.41/min); the feed has no classic plan, so the classic fare is var `classic_single_ride_fare_usd` ($4.99). The dashboard says so. It is an upper bound, because members pay a subscription |
| Chronic problem stations | `mart_actions__chronic_stations` | share of observed active time spent empty, full, or either, since collection started |
| Commuter vs leisure profile | `mart_demand__station_profiles` | commuter if weekday-peak share (7-9 h and 16-18 h on weekdays) >= 0.34 and casual share <= 0.16; leisure if weekend share >= 0.29 or casual share >= 0.24; mixed otherwise; under 200 departures not classified. Thresholds are the quartiles of the Jan-Oct 2026 history. Shown on a map |

### Pre-rain rush alert

| Part | Mart | Formula |
|---|---|---|
| Rain onset | `int_weather__hourly_classes` | dry hour (precipitation <= 0.0 mm) followed by a rainy hour (>= 0.5 mm) |
| Uplift, history | `mart_rain__onset_events`, `mart_rain__network_uplift`, `mart_rain__onset_uplift_station` | arrivals in the dry hour before each onset / usual arrivals for that weekday and hour, per station and for the network |
| Live alert | `mart_rain__forecast_outlook`, `mart_rain__alert_stations` | if the forecast shows an onset in the next 12 h: stations with fill ratio >= 0.8 and uplift > 1 (the station's own uplift if its expected arrivals over all onsets >= 5, else the network uplift); expected extra arrivals = usual arrivals x (uplift - 1); docks to free = ceil(usual arrivals x uplift - free docks now) |

**Measured result:** no pre-rain rush exists at network level. Over the 64 rain
onsets of January to October 2026, network arrivals in the hour before rain were
0.976 times the usual level: 0.94 on weekdays (48 onsets) and 1.15 on weekends
(16 onsets, a small sample). The analysis is kept; the Rain alert page shows this
result, and the live alert lists only stations whose own history shows an uplift.

## Data quality

dbt data tests run on every build and fail the build loudly. They are written in
this repository (`dbt/tests/generic/`), so nothing is downloaded at run time.

| Check | Where |
|---|---|
| unique and not-null keys | every staging, intermediate and mart key (`unique`, `not_null`, `unique_combination`) |
| accepted values | bike type, rider type, station state, match method, reject reason, profile, weather class |
| relationships | `fct_station_status`, `fct_trips` (both ends) and station marts -> `dim_station` |
| ranges | trip durations within [60 s, 24 h]; counts, minutes and bikes >= 0; shares within [0, 1]; coordinates inside New York; snapshot time <= 180 s |
| freshness | newest GBFS snapshot younger than 15 minutes (`recent_timestamp` on `mart_quality__freshness`) |
| not empty | `dim_station`, facts and the live marts |

Trip rows are never dropped silently. `int_trips__validated` gives each row a
reject reason (first match wins), and the Data quality page counts them:

| Reason | Rule | Rows Jan-Oct 2026 |
|---|---|---|
| `bad_timestamp` | start or end not parseable, or start more than a day outside the file's month | 4 |
| `outside_history` | start before the first or after the last loaded month (31 December trips in the January file) | 210 |
| `invalid_value` | missing ride id, unknown bike or rider type | 0 |
| `duplicate` | ride id already seen in an earlier row | 512 |
| `no_station` | start or end station missing (e-bike left outside a dock) | 140,930 |
| `outside_nyc` | start or end station in Jersey City or Hoboken | 2,728 |
| `impossible_duration` | under 60 s or over 24 h | 260 |
| `csv_parse_error` | CSV line the reader could not parse (counted at load) | 0 |

40,087,464 of 40,231,898 rows (99.64%) are valid.

Other checks: GBFS `last_reported` values before 2020 (feed placeholders) become
null, and stations whose last report is more than 60 minutes old are listed as
stale. Snapshots fetched twice are removed on `station_id + last_updated`.

When a model fails, the scheduler does not publish. When only a data test fails,
it still publishes the marts that were built (each page shows its "as of" time)
and records the failure, which fires a Grafana alert.

## Monitoring and alerts

Grafana (http://localhost:3000) is provisioned from files in
`monitoring/grafana/`. Data sources, the dashboard and the alert rules appear
automatically. The dashboard "Bikeshare platform operations" (folder Platform)
covers:

- freshness per source, GBFS feed age, stations not reporting (list);
- collector success rate and p95 latency per feed (Prometheus), fetches per hour, collection gaps over 3 minutes;
- pipeline run history, durations and failures (`ops.pipeline_runs`);
- dbt results of the latest invocation and failing tests (`ops.dbt_test_results`);
- container CPU, memory and restarts (cAdvisor);
- Postgres health (postgres-exporter);
- a log explorer and log volume by level (Loki), filterable by service, level and text.

Alert rules (Alerting > Alert rules):

| Alert | Condition |
|---|---|
| GBFS data older than 5 minutes | now - newest `station_status` `last_updated` seen by the collector > 5 min for 2 min, or no fetch recorded |
| Pipeline job failed | any job with status `failed` in the last 10 minutes |
| Data quality test failed | any dbt test with status `fail` or `error` in the last 10 minutes |

No notification channel is configured. Add a contact point in Grafana to receive
e-mails or chat messages.

Logging: every Python service writes key=value lines with `level=` and
`service=` to stdout and to `logs/<service>.log`. Promtail ships those files
to Loki.

## Operations

### Re-running loads

All loads are idempotent: running them again never duplicates data.

| What | Command (venv; with Docker prefix `docker compose exec scheduler`) | Behaviour |
|---|---|---|
| GBFS files -> raw | `python -m loaders.gbfs_loader` | loads only files not in `raw.gbfs_loaded_files` |
| Weather | `python -m loaders.weather_loader` | fetches both APIs, saves the responses, loads files not yet loaded; `--no-fetch` only loads |
| Trips, all months | `python -m loaders.trips_loader` | skips months whose GCS object generation and size are unchanged |
| Trips, one month again | `python -m loaders.trips_loader --month 2026-03 --force` | deletes and reloads that month in one transaction |
| Trips from local zips | `python -m loaders.trips_loader --source-dir tests/fixtures/trips` | same, from a folder instead of GCS |
| Everything once | `python -m scheduler.main --once` | the startup sequence, then exit |
| dbt only | `cd dbt`, then `dbt build --profiles-dir .` | full build; live only: `--select tag:live+ --exclude tag:trips --indirect-selection cautious` |

With Docker the scheduler already holds the warehouse. Run manual loads with
`docker compose exec scheduler python -m loaders.trips_loader --month 2026-03 --force`.
A second writer would wait for, or fail on, the DuckDB lock.

### Switching from the host collector to the Docker collector

Both collectors write to the same `data/raw/gbfs` folder with the same layout,
and downstream deduplicates snapshots on `station_id + last_updated`. Switching
loses nothing:

1. Start the Docker collector: `docker compose up -d collector`. For a few
   minutes both collectors run. Overlapping snapshots are saved twice under two
   file names and removed in `stg_gbfs__station_status`.
2. Stop the host collector: Ctrl+C in its window, or in PowerShell
   `Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object CommandLine -like '*gbfs_collector*' | ForEach-Object { Stop-Process -Id $_.ProcessId }`.
3. Check: the Data quality page shows no new collection gap, and `dbt build`
   passes the uniqueness test on `station_id` + snapshot time in `stg_gbfs__station_status`.

Starting the Docker collector before stopping the host one avoids a gap. The
extended collector also runs without Postgres or Prometheus (standard library only).

### dbt documentation

The scheduler regenerates the dbt docs after each full build. To browse them with Docker:

```
docker compose exec scheduler sh -c "cd dbt && dbt docs serve --profiles-dir . --port 8081 --host 0.0.0.0 --no-browser"
```

Then open http://localhost:8081 (lineage graph: button at the bottom right).
With the venv, stop the scheduler first (dbt needs the warehouse), then:

```
cd dbt
dbt docs generate --profiles-dir .
dbt docs serve --profiles-dir . --port 8081
```

### Tests and CI

In Docker (any OS, and the way to run them on Windows), from the repository root,
with the platform built:

PowerShell:

```powershell
docker compose run --rm --no-deps -v "${PWD}:/src" -w /src scheduler python -m pytest -p no:cacheprovider
```

Linux / macOS:

```bash
docker compose run --rm --no-deps -v "$PWD:/src" -w /src scheduler python -m pytest -p no:cacheprovider
```

In a venv (Linux, macOS): `python -m pytest`.

The tests cover:
- loader parsing and month detection;
- streaming extraction and idempotent monthly loads;
- GBFS file handling and collector overlap;
- the weather request parameters;
- scheduler failure handling and the atomic swap with retries;
- an end-to-end run on the fixtures: loaders, `dbt build`, publish, and every dashboard page rendered.

The fixtures are a small extract of real data collected for this project
(15 GBFS snapshots, one Open-Meteo archive and forecast response, 3,010 real
trip rows for each of two months). Their origin is in
[tests/fixtures/README.md](tests/fixtures/README.md).

GitHub Actions (`.github/workflows/ci.yml`) runs pytest, loads the fixtures,
runs `dbt build` (every model and test) and `dbt docs generate` on each push.

## Repository layout

```
collector/        GBFS collector (host or Docker)
loaders/          GBFS, weather, trips and pricing loaders
scheduler/        job scheduler, dbt runner, serving publish
common/           settings, logging, ops tracking, DuckDB connection
dbt/              dbt project: models (staging, intermediate, marts), macros, generic tests
app/              Streamlit dashboard (streamlit_app.py, views/)
monitoring/       Postgres init, Prometheus, Loki, Promtail, Grafana provisioning and dashboard
tests/            pytest suite and real fixtures
docs/             KPI definitions, data dictionary, decisions log, progress notes
docker-compose.yml, Dockerfile, Makefile, .env.example, requirements.txt
```

`make` targets (Linux, macOS, or Windows with make installed) wrap the commands
above: `make up`, `make down`, `make logs`, `make test`, `make dbt-build`,
`make dbt-docs`. Python code uses Ruff for consistent formatting and basic
linting. Install it with `python -m pip install ruff`, then run `make format`
to format or `make lint` to check the code.

## Known limitations

- History ends in October 2026, and today is December. "Usual" values and expected
  demand mix seasons, so they overstate a winter day. Each page states this.
- The live departure estimate is a lower bound. A rental and a return at the same
  station within a minute cancel out, and truck pick-ups count as departures.
- Lost trips and chronic shares cover only the time since collection started
  (5 December 2026, 10:56 UTC). Durations already running at that moment are
  shown as "at least".
- Revenue at risk uses single-ride prices for every lost rental. That is an upper
  bound, because members pay a subscription. The classic fare is an assumption,
  as the GBFS pricing feed publishes only the e-bike plan.
- Rebalancing pairs each receiver with its nearest donor only. When that donor's
  surplus is used up, no second donor is proposed. Truck capacity and routing
  are not modelled.
- Weather comes from one point in Midtown. The archive's grid cell (ERA5,
  about 25 km) is centred west of Manhattan.
- `fct_station_status` is rebuilt in full every 5 minutes. That takes seconds for
  days of snapshots, but would need an incremental model for months of collection.
- Alerts have no notification channel.
- On Windows with Smart App Control enabled, the venv's pandas DLL can be blocked
  (seen on the development laptop). The Docker setup is unaffected.

## With one more week

- Make the snapshot intervals and lost-trip models incremental, so weeks of live
  data stay cheap.
- Seasonal baselines: expected demand from the same months of the previous year
  (2025 trip files) or weighted by temperature, instead of a January-to-October mean.
- Rebalancing as a small optimisation (min-cost flow with truck capacity), not a
  greedy nearest pairing.
- Weather per borough (several Open-Meteo points) and a test of the pre-rain
  uplift per area rather than network-wide.
- Notification channel for the alerts, and an SLO view of feed availability.
- Backfill of station history from earlier trip years, to reduce trip-only stations.
