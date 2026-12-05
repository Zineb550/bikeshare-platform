"""Fetch hourly New York weather from Open-Meteo and load it into `raw.weather_hourly`.

Two sources, both requested with `timezone=America/New_York` so `time` is
New York local time, the same clock as trip `started_at`:

- `archive`  (archive-api.open-meteo.com): reanalysis from WEATHER_HISTORY_START
  to today. Its most recent hours are model output, not observations, so
  staging only keeps archive hours earlier than the fetch time.
- `forecast` (api.open-meteo.com): the last 7 days, today and the next 2 days.

Each response is saved unchanged (gzipped) under
`data/raw/weather/<source>/dt=YYYY-MM-DD/<source>_<YYYYMMDDTHHMMSSZ>.json.gz`,
then every file not yet in `raw.weather_loaded_files` is flattened to one row
per hour. Loading is idempotent per file; staging keeps the latest fetch per
hour and source, and prefers archive over forecast when both cover an hour.

Usage: python -m loaders.weather_loader [--no-fetch]
"""

from __future__ import annotations

import argparse
import gzip
import logging
import time
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import duckdb
import requests

from common.config import Settings, load_settings
from common.logging_setup import setup_logging
from common.warehouse import as_sql_path, connect_warehouse

log = logging.getLogger("weather_loader")

NEW_YORK = ZoneInfo("America/New_York")
SOURCES = {
    "archive": "https://archive-api.open-meteo.com/v1/archive",
    "forecast": "https://api.open-meteo.com/v1/forecast",
}
HOURLY_VARIABLES = {
    "temperature_2m": "DOUBLE",
    "precipitation": "DOUBLE",
    "rain": "DOUBLE",
    "snowfall": "DOUBLE",
    "wind_speed_10m": "DOUBLE",
    "weather_code": "BIGINT",
}
FORECAST_PAST_DAYS = 7
FORECAST_DAYS = 3
RETRIES = 3


def request_params(settings: Settings, source: str, now_utc: datetime) -> dict[str, str | int | float]:
    """Query string for one source; dates are New York calendar dates."""
    params: dict[str, str | int | float] = {
        "latitude": settings.weather_latitude,
        "longitude": settings.weather_longitude,
        "hourly": ",".join(HOURLY_VARIABLES),
        "timezone": "America/New_York",
    }
    if source == "archive":
        params["start_date"] = settings.weather_history_start
        params["end_date"] = now_utc.astimezone(NEW_YORK).date().isoformat()
    else:
        params["past_days"] = FORECAST_PAST_DAYS
        params["forecast_days"] = FORECAST_DAYS
    return params


def fetch(url: str, params: dict) -> bytes:
    """GET with a few retries; Open-Meteo occasionally answers 5xx under load."""
    last_error: Exception | None = None
    for attempt in range(1, RETRIES + 1):
        try:
            response = requests.get(url, params=params, timeout=60)
            if response.status_code >= 400:
                raise requests.HTTPError(f"HTTP {response.status_code}: {response.text[:300]}")
            response.json()  # fail fast on a non-JSON body
            return response.content
        except (requests.RequestException, ValueError) as exc:
            last_error = exc
            log.warning("weather fetch failed attempt=%d url=%s error=%s", attempt, url, exc)
            time.sleep(5 * attempt)
    raise RuntimeError(f"weather fetch failed after {RETRIES} attempts: {last_error}")


def save_raw(root: Path, source: str, body: bytes, fetched_at: datetime) -> Path:
    """Write the response unchanged, atomically (temp file then rename)."""
    folder = root / source / f"dt={fetched_at:%Y-%m-%d}"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"{source}_{fetched_at:%Y%m%dT%H%M%SZ}.json.gz"
    tmp = folder / f".{target.name}.tmp"
    with gzip.open(tmp, "wb") as fh:
        fh.write(body)
    tmp.replace(target)
    return target


def ensure_raw_tables(con: duckdb.DuckDBPyConnection) -> None:
    con.execute("CREATE SCHEMA IF NOT EXISTS raw")
    variables = ",\n".join(f"{name} {sql_type}" for name, sql_type in HOURLY_VARIABLES.items())
    con.execute(
        f"""
        CREATE TABLE IF NOT EXISTS raw.weather_hourly (
            source VARCHAR NOT NULL,
            time_local VARCHAR NOT NULL,
            {variables},
            grid_latitude DOUBLE,
            grid_longitude DOUBLE,
            response_timezone VARCHAR,
            fetched_at_utc TIMESTAMP NOT NULL,
            source_file VARCHAR NOT NULL,
            loaded_at TIMESTAMPTZ NOT NULL
        )"""
    )
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS raw.weather_loaded_files (
            source_file VARCHAR PRIMARY KEY,
            rows_loaded BIGINT NOT NULL,
            loaded_at TIMESTAMPTZ NOT NULL
        )"""
    )


def find_new_files(con: duckdb.DuckDBPyConnection, root: Path) -> list[Path]:
    loaded = {r[0] for r in con.execute("SELECT source_file FROM raw.weather_loaded_files").fetchall()}
    files = sorted(root.glob("*/dt=*/*.json.gz"))
    return [p for p in files if not p.name.startswith(".") and p.relative_to(root).as_posix() not in loaded]


def load_file(con: duckdb.DuckDBPyConnection, root: Path, path: Path) -> int:
    """Flatten one response (parallel hourly arrays) to one row per hour."""
    source_file = path.relative_to(root).as_posix()
    source = source_file.split("/", 1)[0]
    stamp = path.name.rsplit("_", 1)[1].removesuffix(".json.gz")
    fetched_at = datetime.strptime(stamp, "%Y%m%dT%H%M%SZ")
    hourly_type = (
        "STRUCT(" + ", ".join(["time VARCHAR[]"] + [f"{n} {t}[]" for n, t in HOURLY_VARIABLES.items()]) + ")"
    )
    unnests = ", ".join(f"unnest(hourly.{n}) AS {n}" for n in HOURLY_VARIABLES)
    con.execute("BEGIN TRANSACTION")
    try:
        before = con.execute("SELECT count(*) FROM raw.weather_hourly").fetchone()[0]
        # unnest() of several same-length lists in one SELECT zips them row by row.
        con.execute(
            f"""
            INSERT INTO raw.weather_hourly
            SELECT ?, unnest(hourly.time), {unnests}, latitude, longitude, timezone, ?, ?, now()
            FROM read_json('{as_sql_path(path)}', compression='gzip', format='auto',
                           columns={{latitude: 'DOUBLE', longitude: 'DOUBLE', timezone: 'VARCHAR',
                                     hourly: '{hourly_type}'}})
            """,
            [source, fetched_at, source_file],
        )
        rows = con.execute("SELECT count(*) FROM raw.weather_hourly").fetchone()[0] - before
        con.execute("INSERT INTO raw.weather_loaded_files VALUES (?, ?, now())", [source_file, rows])
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    return rows


def run(settings: Settings, fetch_new: bool = True) -> int:
    """Fetch both sources, then load every unloaded raw file. Return rows added.

    A failed fetch does not prevent loading what was fetched; the job is
    still reported as failed afterwards so the monitoring shows it.
    """
    root = settings.raw_weather_dir
    errors = []
    if fetch_new:
        for source, url in SOURCES.items():
            now_utc = datetime.now(timezone.utc)
            try:
                body = fetch(url, request_params(settings, source, now_utc))
                saved = save_raw(root, source, body, now_utc)
                log.info("saved weather source=%s file=%s bytes=%d", source, saved.name, len(body))
            except Exception as exc:  # noqa: BLE001 - keep going with the other source
                errors.append(f"{source}: {exc}")
                log.error("weather source failed source=%s error=%s", source, exc)

    total = 0
    con = connect_warehouse(settings)
    try:
        ensure_raw_tables(con)
        for path in find_new_files(con, root):
            rows = load_file(con, root, path)
            total += rows
            log.info("loaded weather file=%s rows=%d", path.name, rows)
    finally:
        con.close()
    if errors:
        raise RuntimeError("; ".join(errors))
    return total


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--no-fetch", action="store_true", help="only load raw files already on disk")
    args = parser.parse_args()
    settings = load_settings()
    setup_logging("weather_loader", settings.log_dir)
    run(settings, fetch_new=not args.no_fetch)


if __name__ == "__main__":
    main()
