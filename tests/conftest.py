"""Shared fixtures: settings pointing at a temporary data folder and the real fixture extract.

tests/fixtures holds a small extract of real data (see tests/fixtures/README.md);
no test uses generated or mocked datasets.
"""

from __future__ import annotations

import shutil
import sys
from dataclasses import replace
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
FIXTURES = REPO_ROOT / "tests" / "fixtures"
sys.path.insert(0, str(REPO_ROOT))

from common.config import load_settings  # noqa: E402


def make_settings(tmp_path: Path):
    """Settings whose every path lives under `tmp_path`, with the GBFS and weather
    fixture files copied in as the raw folders (trips are loaded from FIXTURES/trips)."""
    data = tmp_path / "data"
    shutil.copytree(FIXTURES / "gbfs", data / "raw" / "gbfs")
    shutil.copytree(FIXTURES / "weather", data / "raw" / "weather")
    return replace(
        load_settings(),
        data_dir=data,
        raw_gbfs_dir=data / "raw" / "gbfs",
        raw_trips_dir=data / "raw" / "trips",
        raw_weather_dir=data / "raw" / "weather",
        warehouse_path=data / "warehouse" / "test.duckdb",
        serving_path=data / "serving" / "serving.duckdb",
        log_dir=tmp_path / "logs",
        duckdb_memory_limit="1GB",
        duckdb_threads=2,
        trips_bucket="",
        trips_months=0,
        gcs_credentials_path=None,
        ops_db_url="",
    )


@pytest.fixture
def settings(tmp_path):
    return make_settings(tmp_path)


@pytest.fixture(scope="session")
def trip_zips() -> Path:
    return FIXTURES / "trips"
