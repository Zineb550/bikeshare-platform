# Decisions

Why the platform is built the way it is. Each entry gives the choice, the reason, and
what was given up.

## Stack

| Choice | Why | Trade-off |
|---|---|---|
| DuckDB as the warehouse | 40 million trip rows fit in one local file and scan in seconds. No server is needed, and it reads CSV and gzipped JSON directly | Only one writer at a time. Handled by making the scheduler the only writer and publishing a separate serving file |
| dbt (dbt-duckdb) for transformations | Layered SQL models with documentation, lineage and data tests in one place, so every KPI is reviewable SQL | A full build takes 5 to 10 minutes, so the 5-minute job builds only the live models and their descendants |
| Separate `serving.duckdb` | The dashboard must not block the writer, and DuckDB cannot open a file read-only while another process writes it. The scheduler copies the marts to a temporary file and renames it over the old one | Data shown is as of the last publish (at most about 5 minutes old) |
| Python `schedule` library in one process | Jobs run one after another, which guarantees a single writer without any locking. A failing job is caught and recorded | No parallel jobs. A long full build delays the next live cycle |
| Streamlit | Six pages in plain Python, default theme, auto-refresh with `st.fragment(run_every=30)` | Limited layout control |
| Postgres for ops metadata | Grafana queries it natively, and run history survives warehouse rebuilds | One more container |
| Prometheus, cAdvisor, postgres-exporter, Loki, Promtail, Grafana | Standard open-source stack. Everything is provisioned from files, so nothing is clicked by hand | Several containers. Memory use is about 600 MB in total |
| cAdvisor v0.55.1 | v0.52.1 could not read container layers with Docker Desktop's containerd image store | none |
| Pinned versions | Python packages in `requirements.txt` and every image tag fixed, for reproducible builds | Upgrades are manual |

## Data sources

- **Trip history from the project GCS bucket**, not the public Citi Bike S3 site.
  - The brief provides the bucket. It holds January to October 2026 as one zip per month.
  - The loader keeps the GCS object generation and size, so a month is reloaded only when its file changes.
  - Jersey City files (`JC-...`) are ignored: the month pattern is anchored.
- **Trip columns kept as text in `raw.trips`.** Loading never fails on a malformed value. Typing happens in staging, and every rejected row keeps a reason.
- **GBFS through the existing collector.** It was already running on the host and had to keep running unchanged.
  - The Docker version is the same script, extended with optional metrics and ops logging.
  - It still runs with the standard library only.
- **Weather from Open-Meteo**, archive API for history and forecast API for today and the next days.
  - It is free and keyless, gives hourly precipitation, and has a time zone parameter (`America/New_York`) that matches the trip clock.
  - Raw responses are saved before loading, like the GBFS files.
- **Prices from the GBFS `system_pricing_plans` feed**, fetched at startup and daily.
  - The feed publishes only the e-bike plan, so the classic fare is a labelled assumption (var `classic_single_ride_fare_usd`).

## Modelling

- **Station key.**
  - Trips use the GBFS `short_name` (checked: 98.0% match at a median distance of 0 m).
  - The rest fall back to the same normalised name, then to the nearest GBFS station within 150 m.
  - Still unmatched numbers become `trip:<number>` stations, so no trip loses its station.
- **New York scope** is decided in one place, `stg_gbfs__station_information.is_nyc`.
  - It uses the region name, and the short_name prefix when the region is missing (12 stations have none).
- **Snapshot time is capped at 180 s.**
  - The collector polls every 60 s, and a snapshot normally stands for 60 s.
  - A longer gap means the collector was down. Counting that time as "empty" would invent lost trips.
- **Lost-trip intervals are split at hour boundaries.**
  - Without the split, a snapshot at 10:59 assigned 3 minutes to hour 10, so an hour could hold more than 60 minutes (61.02 was measured).
  - The range test now caps observed minutes at 60.
- **History window filter (`outside_history`).**
  - The January file holds 210 trips from 31 December 2025. They created a fake month with an 8,600% month-over-month jump.
  - Trips outside the loaded months are rejected with their own reason.
- **Usual demand divides by calendar weekdays, not by days with trips**, so quiet hours count as zero and averages are not inflated.
- **Station profile thresholds are quartiles of the observed distribution.**
  - Round numbers chosen first (for example 50% peak share) classified only 24 stations as commuter.
  - Quartiles make the classes describe the top and bottom of the real distribution. They are vars, so they can be changed.
- **Top routes: exact median only for the top 500.** An exact median over 1.58 million pairs did not finish in 8 minutes.
- **Freshness test on `mart_quality__freshness`, not on staging.**
  - At startup the GBFS load can be older than 15 minutes while the trips load runs. A failing test in staging made dbt skip every downstream model, and only 13 tables were published.
  - On the leaf model, the test fails loudly, alerts, and still lets the marts build.
- **All DuckDB sessions run in UTC.** The development machine is in Africa/Casablanca. Without this, timestamp casts would shift with the host's time zone.

## Operations

- **Publish unless a model failed.** A failed data test still publishes, so the dashboard keeps today's data, but it alerts in Grafana. A failed model, or a crashed dbt, keeps the previous serving file.
- **Idempotent loads.**
  - GBFS and weather files are tracked in a manifest table.
  - A trip month is replaced with DELETE + INSERT in one transaction.
  - Duplicates from overlapping collectors are removed in staging.
- **Named Docker volumes for the DuckDB files.** They keep the files off the Windows file system (OneDrive sync and antivirus locks, slow bind mounts). Raw files stay in `./data/raw` so the host collector and the Docker collector share them.
- **Secrets.** The GCS key is mounted read-only at `/run/secrets/gcs-key.json`, and only its path is in `.env`. `.env`, key files, `data/` and `logs/` are git-ignored.

## Measured results that changed the design

- **No pre-rain rush at network level** (uplift 0.976 over 64 onsets). The alert therefore relies on each station's own history and never flags stations on the network figure. See [kpis.md](kpis.md).
- **Rain cuts demand by about 43%** (rainy hours carry 56.9% of comparable dry-hour trips). This is shown on the Demand page.
