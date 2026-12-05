# Progress log

Working notes for whoever continues this build (person or new session). Last
updated 2026-12-05, about 14:30 UTC (09:30 New York). The README is not written
yet; this file is the source of truth until it is.

## 1. Context in one paragraph

Citi Bike operations data platform for the Artefact hackathon (brief: the
original task prompt, sections 1-9). Three sources: live GBFS feed (collected
every minute by a host process started at 10:56 UTC today), monthly trip zips
January-October 2026 in GCS, Open-Meteo weather. Stack fixed by the brief: Python
loaders, `schedule`-based scheduler, DuckDB (raw, staging, intermediate, marts), dbt-core
+ dbt-duckdb, Streamlit + pydeck + Plotly, Postgres + Prometheus + cAdvisor +
postgres-exporter + Loki + Promtail + Grafana, Docker Compose, GitHub Actions.

## 2. Status by milestone

| # | Milestone | Status | Commit |
|---|---|---|---|
| 1 | Loaders (GBFS, weather, trips, pricing) | done, run on real data | `add gbfs, weather and trips loaders` |
| 2 | dbt staging + dimensions | done | `add dbt staging, marts and tests` |
| 3 | Live marts | done | same |
| 4 | Batch marts | done | same |
| 5 | Combined marts (lost trips, rebalancing, rain alert) | done | same |
| 6 | Scheduler + serving publish | done, run once for real (`--once`) | `add scheduler and serving publish` |
| 7 | Streamlit dashboard (6 pages) | done, all pages rendered on real data (AppTest) | `add streamlit dashboard` |
| 8 | Monitoring stack | configs written and running in Docker, verified via APIs | NOT COMMITTED yet |
| 9 | Docker Compose | `docker compose up -d --build` works, 10 containers up | NOT COMMITTED yet |
| 10 | Tests + CI | pytest suite written, 28/35 pass; CI workflow not written | NOT COMMITTED yet |
| 11 | README + docs | not started (this file only) | - |

Uncommitted at the time of writing: `monitoring/` (prometheus, loki, promtail,
grafana provisioning + dashboard JSON + alert rules), `docker-compose.yml`,
`Dockerfile`, `.dockerignore`, `tests/` (all tests + fixtures), `pytest.ini`,
`loaders/trips_loader.py` (`--source-dir` option, anchored month regex),
`app/streamlit_app.py` + `app/serving.py` (dashboard logging), `.env.example`
(key path now `./gcs-key.json`, memory note), this file.

## 3. Open issue right now (blocker on this laptop, not in the code)

**Windows Smart App Control blocks `pandas` in the venv.** Since about 14:26 UTC,
`import pandas` in `.venv` fails with `ImportError: DLL load failed while
importing lib: Une strategie de controle d'application a bloque ce fichier`.
Code Integrity log event 3077/3118 ("Smart App Control Block") on
`.venv\Lib\site-packages\pandas\_libs\lib.cp312-win_amd64.pyd`. The same import
worked at 14:05. The file has the `ReparsePoint` attribute: OneDrive turned it
into a Files On-Demand placeholder, after which Smart App Control (enforce mode)
no longer trusts the unsigned DLL. Tried: `attrib +P -U /S /D .venv\*` (pin
locally): still blocked. Then created a fresh venv outside OneDrive
(`%LOCALAPPDATA%ikeshareenv`, same pinned requirements): **also blocked**. So
OneDrive is not the cause: Smart App Control now refuses this unsigned pandas
3.1.2 DLL wherever it is. Not worked around (it is a Windows security control);
reported to the user.

Impact: only the venv on this laptop (dashboard and pandas-based tests). Docker is
not affected (Linux containers). duckdb, dbt and the loaders still work in the venv.

Options (decision for the user):
1. Recreate the venv outside OneDrive, e.g. `%LOCALAPPDATA%\bikeshare\.venv`
   (simplest; README can say "create the venv outside a OneDrive folder").
2. Move the whole repo outside OneDrive (also avoids OneDrive syncing 8 GB of
   `data/` and locking files; the host collector writes to `data/raw/gbfs` so it
   would have to keep writing there or be switched to Docker first).
3. Turn Smart App Control off (Windows Security > App & browser control). Not
   reversible without reinstalling Windows: not recommended.
4. Use Docker only for the dashboard and tests on this laptop.

## 4. Facts verified on the real data

- GBFS is version 1.1 (`gbfs.lyft.com/gbfs/1.1/bkn/...`). 2,520 stations in the feed.
- `system_regions`: 70 = JC District, 71 = NYC District, 185 = Bronx (0 stations
  today), 311 = Hoboken District, plus 158 "8D", 189 "IC HQ", 190 "testzone".
  12 stations have no `region_id`; 3 of them are Hoboken (`HB6xx`).
- Jersey City short_names start with `JC`, Hoboken with `HB`. NYC rule: region name
  in var `nyc_region_names` (NYC District, Bronx); if region missing/unknown,
  short_name not starting with JC/HB. Result: 2,411 NYC stations, 109 excluded.
- `last_reported` contains placeholders (minimum 86400 = 1970-01-02): set to null
  below var `min_valid_epoch` (2020-01-01).
- station_status also has `legacy_id`, `num_scooters_*`, `eightd_has_available_keys`.
  `num_ebikes_available` is included in `num_bikes_available` (never larger).
- The feed sometimes updates every 120 s instead of 60 s (cadence of
  `last_updated`), so snapshots are 1-2 min apart.
- `system_pricing_plans` exists but lists only `EBIKE_SINGLE_RIDE`: price "4.99"
  (unlock) and the per-minute rate only in the description ("$0.41 per minute").
  No classic plan: classic fare is a documented var (4.99).
- Trips: GCS bucket `dbtaquila-bikeshare-history` (bucket name given by the user;
  the service account `student-reader@dbtaquila-9d4d` cannot list buckets:
  403 `storage.buckets.list`, but can list and read the bucket's objects).
  Objects: `202601`..`202610-citibike-tripdata.zip`, 0.16-1.05 GB, 2-6 CSV parts each.
  40,231,898 rows in total, 0 unparseable CSV lines, header identical across parts.
- Trip `start/end_station_id` = GBFS `short_name` (confirmed): 98.0% of trip
  starts+ends match by short_name with a median distance of 0 m; with the name
  and nearest-coordinates fallbacks, 99.76%. 18 trip station numbers stay
  unmatched (0.24% of trip ends) and become `trip:<number>` rows in `dim_station`.
- Trip validation (Jan-Oct): 99.64% valid; rejected: no_station 140,930 (e-bikes
  left outside a dock), outside_nyc 2,728, duplicate 512, impossible_duration 260,
  bad_timestamp 4, plus 210 trips starting 31 Dec 2025 in the January file
  (now `outside_history`).
- Open-Meteo archive (requested up to today) returns values up to 23:00 today:
  recent/future hours are model output. Grid point of the archive is
  40.738, -74.043 (ERA5 cell); forecast grid point 40.736, -73.984. No duplicate
  local hours at the DST change (Nov 1).
- Weather: rainy hours have 56.9% of the trips of comparable dry hours
  (same hour of day and weekday/weekend). 562 rainy hours.
- **Pre-rain rush: not found at network level.** 64 rain onsets in the history;
  arrivals in the dry hour before onset = 0.976 x usual (weekday 0.94 over 48
  onsets, weekend 1.15 over 16 onsets). The dashboard states this as measured.
  Must be reported to the user as the brief asks.
- Live numbers at about 08:20 New York (Saturday): 139 empty, 122 full, 11.2% of
  active stations empty or full; 112 rebalancing moves (857 bikes, median 764 m);
  lost so far today: 161 rentals, 217 returns, $1,256 revenue at risk.
- The host machine time zone is Africa/Casablanca: every DuckDB session is set to
  `TimeZone = 'UTC'` so results never depend on the host.

## 5. Decisions and why

| Decision | Why |
|---|---|
| Collector extended in place (`collector/gbfs_collector.py`) with optional Postgres fetch logging and Prometheus metrics; output path and format unchanged; stdlib-only still works | Brief allows it; editing the file does not affect the running host process (PID 5452). Imports of psycopg / prometheus_client are optional |
| `system_pricing_plans` fetched by `loaders/pricing_fetcher.py` (scheduler, startup + daily) using the collector's own `save_raw` | The running collector must not be restarted, and prices change rarely |
| Raw GBFS tables are flattened per station with values as received (types from JSON), plus `feed_last_updated`, `fetched_at_utc` (from file name), `source_file`, `loaded_at`; file manifest `raw.gbfs_loaded_files` | Idempotent per file; inserted in one transaction with the manifest |
| Dedup of snapshots on `station_id + feed last_updated` in `stg_gbfs__station_status` (incremental, delete+insert on that key) | Overlap of two collectors during a switch |
| Status staging excludes stations *known* to be outside NYC, not "not known to be NYC" | A new station can appear in status before station_information (30 min cadence); incremental rows would otherwise be lost forever |
| Station state: inactive (not installed, or neither renting nor returning, or 0 bikes and 0 docks), empty (renting, 0 bikes), full (returning, 0 docks), ok | Brief definitions; 0/0 stations are maintenance, not rebalancing |
| "Now" for live marts = latest snapshot time, not wall clock | Honest "as of"; deterministic on fixtures |
| `represented_seconds` = time to next snapshot, capped at 180 s (var) | Beyond that the collector was down; state unknown |
| Lost trips: snapshot intervals split at hour boundaries | Found by the range test (61.02 observed minutes in an hour): intervals crossing :00 were counted entirely in the earlier hour |
| Expected demand averages divide by every weekday since the station's first trip | Zero-trip hours count (brief), stations opened mid-year not diluted |
| `outside_history` reject reason; history window = loaded months | 210 trips from 31 Dec 2025 in the January file created a fake December month (+8,600% MoM) and a near-empty extra day in weekday averages |
| `int_trips__station_lookup` (names/positions from trips) for batch marts instead of `dim_station` | Otherwise batch marts become descendants of live models and are rebuilt every 5 min |
| Live job selection: `--select tag:live+ --exclude tag:trips --indirect-selection cautious` | `int_trips__station_match` reads GBFS stations, which put the whole trips chain under `tag:live+` (1 min 39 s); with the exclusion: 9.5 s, 119 nodes |
| Top routes: choose the top 500 by count first, exact median only for those | Exact median over 1.58 M route groups ran for more than 8 minutes |
| Serving publish even if data tests fail, but not if a model fails | A failed test is recorded and alerted, but the marts are still the best data; each page shows its as-of time |
| Revenue at risk = lost rentals x average fare; e-bike fare from feed (4.99 + 0.41/min x median e-bike minutes 9.38) and classic fare var 4.99, weighted by e-bike share (72%) | Feed has only the e-bike plan; members pay a subscription so it is an upper bound (said in the dashboard) |
| Station profile thresholds = quartiles of Jan-Oct 2026 (commuter: weekday-peak share >= 0.34 and casual <= 0.16; leisure: weekend >= 0.29 or casual >= 0.24) | First guesses gave only 24 commuter stations; now 290 commuter, 902 leisure, 1,176 mixed, 46 insufficient |
| Rebalancing: nearest donor per receiver within 1,500 m, donor surplus allocated in receiver priority order (usual departures next hour) | Simple, explainable; limitation: a receiver whose nearest donor is exhausted is not offered a second donor |
| Today-vs-usual baseline = all history months for that weekday/hour | Formula of the brief; caveat "history ends in October, seasons mixed" shown on the page |
| Rain onset = dry hour (precip <= 0.0 mm) followed by rainy hour (>= 0.5 mm); station uplift used only if expected arrivals over all onsets >= 5, else network uplift | Vars; noisy small stations |
| Map colours: empty orange, full blue, ok aqua, inactive gray | Red/green failed the colour-blind check (deutan dE 4.0); the three slots pass all-pairs; maps always have a legend and a table view |
| Warehouse and serving in Docker named volumes; raw and logs bind-mounted | DuckDB on a Windows bind mount is slow and OneDrive locks files; raw must be shared with the host collector |
| cAdvisor `v0.55.1` instead of `v0.52.1` | Docker 29 uses the containerd snapshotter; v0.52.1 failed "failed to identify the read-write layer ID" and reported no container names |
| GCS key: `.env` `GOOGLE_APPLICATION_CREDENTIALS=./gcs-key.json`; mounted read-only at `/run/secrets/gcs-key.json` in the scheduler container | Never in the image (`.dockerignore`), never in git (`.gitignore`) |
| Git identity: repo-local `user.name zineb`; commit messages short, no AI attribution | Brief rule 7 (user instruction overrides the default attribution) |

## 6. Layout

```
collector/gbfs_collector.py      live collector (host or Docker)
common/config.py                 settings from env/.env, paths relative to repo root
common/logging_setup.py          key=value logs to stdout + logs/<service>.log
common/ops.py                    Postgres ops writer (failure tolerant) + track_run()
common/warehouse.py              DuckDB connection (memory limit, UTC, spill dir)
loaders/gbfs_loader.py           raw GBFS files -> raw.gbfs_* (manifest raw.gbfs_loaded_files)
loaders/pricing_fetcher.py       fetch system_pricing_plans into data/raw/gbfs
loaders/weather_loader.py        Open-Meteo archive+forecast -> data/raw/weather -> raw.weather_hourly
loaders/trips_loader.py          GCS (or --source-dir) zips -> raw.trips, per-month replace, raw.trip_loads
scheduler/main.py                startup / 5 min / hourly :07 / daily 08:30 UTC jobs
scheduler/dbt_runner.py          dbt subprocess + run_results.json parsing
scheduler/publish.py             marts -> serving.duckdb (temp file + atomic swap with retry), ops export
app/streamlit_app.py             navigation; app/serving.py read-only queries; app/ui.py helpers
app/views/{live_board,actions,demand,trends,rain_alert,data_quality}.py
dbt/                             project, profiles.yml (env based), macros, generic tests
monitoring/postgres/init.sql     ops schema: pipeline_runs, collector_fetches, dbt_test_results, data_freshness, stale_stations
monitoring/prometheus, loki, promtail, grafana/{provisioning,dashboards}
tests/                           pytest + fixtures (real extract, see tests/fixtures/README.md)
```

dbt models (46 + tests; "One row = ..." in every yml):
- staging: `stg_gbfs__{regions,station_information,station_status,pricing_plans}`,
  `stg_trips__trips`, `stg_weather__hourly`
- intermediate: `int_gbfs__station_latest`, `int_trips__{station_ids,station_match,validated,station_lookup,station_hourly,history_calendar,network_hourly}`,
  `int_demand__station_weekday_hour`, `int_weather__hourly_classes`, `int_pricing__average_fare`
- marts core: `dim_station`, `fct_station_status`, `fct_trips`
- marts: `mart_live__{station_current,network_status}`,
  `mart_actions__{lost_trips_hourly,lost_trips_station_today,lost_trips_network_hourly,revenue_at_risk_today,rebalancing_moves,chronic_stations}`,
  `mart_demand__{station_weekday_hour,network_weekday_hour,top_routes,weather_impact,weather_impact_summary,station_profiles}`,
  `mart_trends__{monthly_usage,today_vs_usual}`,
  `mart_rain__{onset_uplift_station,onset_events,network_uplift,forecast_outlook,alert_stations}`,
  `mart_quality__{freshness,collection_gaps,station_match,trip_rejections,stale_stations}`,
  `mart_meta__kpi_parameters`
- tags: `live` (5 min), `weather` (hourly), `trips` (daily); custom generic tests
  in `dbt/tests/generic/` (accepted_range, unique_combination, recent_timestamp, not_empty).

Full build on real data: 233 nodes, all pass, 4 min 23 s (venv, 16 GB laptop).

## 7. Commands that work (PowerShell or Git Bash, from the repo root)

Python on this laptop is not on PATH: `C:\Users\zineb\AppData\Local\Programs\Python\Python312\python.exe`.
The venv is `.venv` (see the blocker in section 3).

```
.venv\Scripts\python -m loaders.gbfs_loader
.venv\Scripts\python -m loaders.weather_loader [--no-fetch]
.venv\Scripts\python -m loaders.trips_loader [--month 2026-04] [--force] [--source-dir tests/fixtures/trips]
.venv\Scripts\python -m loaders.pricing_fetcher
.venv\Scripts\python -m scheduler.main [--once] [--skip-startup]
cd dbt; ..\.venv\Scripts\dbt build --profiles-dir .
cd dbt; ..\.venv\Scripts\dbt build --profiles-dir . --select tag:live+ --exclude tag:trips --indirect-selection cautious
.venv\Scripts\streamlit run app/streamlit_app.py
.venv\Scripts\python -m pytest
docker compose up -d --build
```

Service URLs (Docker): dashboard http://localhost:8501, Grafana http://localhost:3000
(admin/admin), Prometheus http://localhost:9090, cAdvisor http://localhost:8080,
Postgres localhost:5432 (ops/ops_password, db ops).

Verified in Docker: all 10 containers up; Grafana data sources healthy
(Postgres, Prometheus, Loki), dashboard "Bikeshare platform operations"
(30 panels) and 3 alert rules provisioned; Prometheus targets collector, cadvisor,
postgres, prometheus all up; Loki has labels for collector, scheduler and loaders.
The Docker scheduler was loading the 10 months into its own warehouse volume
(reusing the downloaded zips) when this file was written: check
`docker compose logs scheduler` for `published tables=`.

## 8. Next steps

1. Resolve the venv blocker (section 3) with the user; rerun `pytest` (7 failing:
   6 dashboard renders blocked by pandas, 1 month-regex case fixed since, rerun).
2. Confirm the Docker scheduler finished its startup, the dashboard at :8501 shows
   data, and Grafana panels show data (pipeline runs, dbt results, freshness).
3. Commit milestone 8-10 (monitoring, compose, tests).
4. Write `.github/workflows/ci.yml`: Python 3.12, `pip install -r requirements.txt`,
   `pytest` (includes the end-to-end dbt build on fixtures), and an explicit
   `dbt build --vars '{"gbfs_max_staleness_minutes": 100000000}'` on a warehouse
   loaded from the fixtures.
5. README (graded): purpose, Mermaid architecture, data flow, quick start Windows
   and Linux/macOS (Docker, then venv), GCS key, URLs and credentials, data model
   with "one row = ..." and how stations/time link the sources, every KPI formula,
   data quality checks, monitoring and alerts, re-running loads, collector switch
   procedure (stop host collector, `docker compose up -d collector`, dedup on
   station_id + last_updated), dbt docs (`dbt docs generate` / `dbt docs serve`),
   known limitations, one more week.
6. `docs/`: data dictionary, decisions log (stack choices), KPI formulas.
7. Final checklist of every requirement and KPI with status and location.

## 9. Known limitations so far

- `fct_station_status` is rebuilt fully every 5 minutes (window functions over all
  snapshots); fine for days of data, should become incremental for weeks.
- Rebalancing offers only the nearest donor per receiver.
- Usual-day and expected-demand baselines mix seasons (history ends October; today is December).
- Departure estimate from the live feed is a lower bound and counts truck pick-ups.
- Weather is one point (Midtown); the archive grid cell is centred west of Manhattan.
- Alerts have no notification channel (visible in Grafana only).
- Grafana logs an error about a missing `provisioning/plugins` folder at start; harmless.
