# Test fixtures: a small extract of real data

Nothing here is generated. Every file is real data collected by this platform on
5 December 2026, copied unchanged except where noted.

| Folder | Content | Origin |
|---|---|---|
| `gbfs/station_status/` | 15 consecutive station_status snapshots, 13:10 to 13:24 UTC | Citi Bike GBFS feed, saved by `collector/gbfs_collector.py` |
| `gbfs/station_information/` | 1 snapshot, 12:56 UTC | same |
| `gbfs/system_regions/` | 1 snapshot, 10:56 UTC | same |
| `gbfs/system_pricing_plans/` | 1 snapshot, 13:17 UTC | same, saved by `loaders/pricing_fetcher.py` |
| `weather/archive/`, `weather/forecast/` | one Open-Meteo archive response (1 January to 5 December 2026) and one forecast response, fetched 13:16 UTC | `loaders/weather_loader.py` |
| `trips/2026{04,05}-citibike-tripdata.zip` | 3,010 real trip rows per month | the monthly zips of the GCS bucket (`TRIPS_BUCKET`) |

Trip extract: from the first CSV part of the April and May 2026 zips, a uniform
random sample of 3,000 rows (reservoir sampling, seed 20261205) plus the first 10
rows of the part with no end station, so the "no station" rejection is exercised.
Rows are unchanged and re-zipped under their original part name.

The file layout matches `data/raw/`, so the loaders read these folders exactly as
they read live data. CI runs `dbt build` on them with
`--vars '{"gbfs_max_staleness_minutes": 100000000}'` because the snapshots are
frozen in time and would otherwise fail the GBFS freshness test.
