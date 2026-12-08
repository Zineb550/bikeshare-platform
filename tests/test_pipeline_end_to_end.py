"""End to end on the real fixture extract: loaders, dbt build (models and tests),
serving publish, and every dashboard page rendering without error.

Slow (about a minute): it runs the real dbt project. The GBFS freshness test is
relaxed through its dbt var because the fixture snapshots are frozen in time.
"""

from pathlib import Path

import duckdb
import pytest

from loaders import gbfs_loader, trips_loader, weather_loader
from scheduler.dbt_runner import run_dbt
from scheduler.publish import publish
from tests.conftest import make_settings

APP = Path(__file__).resolve().parents[1] / "app"
FROZEN_FIXTURE_VARS = '{"gbfs_max_staleness_minutes": 100000000}'


@pytest.fixture(scope="module")
def built(tmp_path_factory, trip_zips):
    settings = make_settings(tmp_path_factory.mktemp("e2e"))
    gbfs_loader.run(settings)
    weather_loader.run(settings, fetch_new=False)
    trips_loader.run(settings, source_dir=trip_zips)
    result = run_dbt(settings, ["build", "--vars", FROZEN_FIXTURE_VARS])
    publish(settings)
    return settings, result


def test_dbt_build_passes_every_model_and_test(built):
    _, result = built
    assert result.return_code == 0, (result.failed_models, result.failed_tests)
    assert not result.failed_models and not result.failed_tests
    assert result.models_built > 30


def test_trip_stations_match_gbfs_short_names(built):
    settings, _ = built
    con = duckdb.connect(str(settings.warehouse_path), read_only=True)
    try:
        share = con.execute(
            "SELECT share_of_trip_ends FROM marts.mart_quality__station_match WHERE match_method = 'short_name'"
        ).fetchone()[0]
        orphans = con.execute(
            "SELECT count(*) FROM marts.fct_trips t LEFT JOIN marts.dim_station d ON t.start_station_key = d.station_key"
            " WHERE d.station_key IS NULL"
        ).fetchone()[0]
    finally:
        con.close()
    assert share > 0.9
    assert orphans == 0


def test_serving_file_holds_marts_but_not_large_facts(built):
    settings, _ = built
    con = duckdb.connect(str(settings.serving_path), read_only=True)
    try:
        tables = {r[0] for r in con.execute("SELECT table_name FROM duckdb_tables()").fetchall()}
    finally:
        con.close()
    assert {"mart_live__network_status", "dim_station", "serving_meta"} <= tables
    assert not {"fct_trips", "fct_station_status"} & tables


@pytest.mark.parametrize("page", ["live_board", "actions", "demand", "trends", "rain_alert", "data_quality"])
def test_dashboard_pages_render(built, page, monkeypatch):
    from streamlit.testing.v1 import AppTest

    settings, _ = built
    monkeypatch.setenv("SERVING_PATH", str(settings.serving_path))
    monkeypatch.syspath_prepend(str(APP))
    at = AppTest.from_file(str(APP / "views" / f"{page}.py"), default_timeout=120).run()
    assert not at.exception, [e.value for e in at.exception]
