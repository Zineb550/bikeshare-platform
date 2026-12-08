"""Central settings for every Python service.

All paths are resolved relative to the repository root unless an absolute
path is given in the environment, so the same code runs unchanged on a
Windows laptop, on Linux, and inside the Docker containers (where the repo
is mounted at /app). Values come from the process environment, which is
filled from `.env` when it exists.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parents[1]

# `override=False`: variables set by Docker Compose or the shell win over .env.
load_dotenv(REPO_ROOT / ".env", override=False)


def _path(env_name: str, default: str) -> Path:
    """Read a path from the environment; relative paths hang off the repo root."""
    value = Path(os.environ.get(env_name) or default)
    return value if value.is_absolute() else REPO_ROOT / value


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    raw_gbfs_dir: Path
    raw_trips_dir: Path
    raw_weather_dir: Path
    warehouse_path: Path
    serving_path: Path
    log_dir: Path
    dbt_project_dir: Path
    duckdb_memory_limit: str
    duckdb_threads: int
    trips_bucket: str
    trips_months: int
    gcs_credentials_path: Path | None
    ops_db_url: str
    weather_latitude: float
    weather_longitude: float
    weather_history_start: str


def load_settings() -> Settings:
    data_dir = _path("DATA_DIR", "data")
    credentials = os.environ.get("GOOGLE_APPLICATION_CREDENTIALS", "").strip()
    return Settings(
        data_dir=data_dir,
        raw_gbfs_dir=_path("RAW_GBFS_DIR", str(data_dir / "raw" / "gbfs")),
        raw_trips_dir=_path("RAW_TRIPS_DIR", str(data_dir / "raw" / "trips")),
        raw_weather_dir=_path("RAW_WEATHER_DIR", str(data_dir / "raw" / "weather")),
        warehouse_path=_path("WAREHOUSE_PATH", str(data_dir / "warehouse" / "bikeshare.duckdb")),
        serving_path=_path("SERVING_PATH", str(data_dir / "serving" / "serving.duckdb")),
        log_dir=_path("LOG_DIR", "logs"),
        dbt_project_dir=_path("DBT_PROJECT_DIR", "dbt"),
        duckdb_memory_limit=os.environ.get("DUCKDB_MEMORY_LIMIT", "4GB"),
        duckdb_threads=int(os.environ.get("DUCKDB_THREADS", "4")),
        trips_bucket=os.environ.get("TRIPS_BUCKET", "").strip(),
        # Quick mode: load only the N most recent months. 0 or empty loads every month.
        trips_months=int(os.environ.get("TRIPS_MONTHS", "").strip() or "0"),
        gcs_credentials_path=_path("GOOGLE_APPLICATION_CREDENTIALS", credentials) if credentials else None,
        ops_db_url=os.environ.get("OPS_DB_URL", "").strip(),
        # Midtown Manhattan (Herald Square): central to the station network.
        weather_latitude=float(os.environ.get("WEATHER_LATITUDE", "40.7484")),
        weather_longitude=float(os.environ.get("WEATHER_LONGITUDE", "-73.9857")),
        weather_history_start=os.environ.get("WEATHER_HISTORY_START", "2026-01-01"),
    )
