"""Trips loader: month detection, streaming extraction, idempotent monthly loads."""

import dataclasses
import zipfile

import duckdb
import pytest

from loaders import trips_loader
from loaders.trips_loader import RemoteZip, extract_csv_parts, list_local_zips, parse_month


@pytest.mark.parametrize(
    "name, month",
    [
        ("202601-citibike-tripdata.zip", "2026-01"),
        ("202610-citibike-tripdata.zip", "2026-10"),
        ("folder/202605-citibike-tripdata.zip", "2026-05"),
        ("202613-citibike-tripdata.zip", None),  # no 13th month
        ("JC-202601-citibike-tripdata.csv.zip", None),  # Jersey City file layout is not a monthly NYC zip
        ("2013-citibike-tripdata.zip", None),  # yearly archive
        ("readme.txt", None),
    ],
)
def test_parse_month(name, month):
    assert parse_month(name) == month


def test_fixture_zips_are_found_by_month(trip_zips):
    months = [z.month for z in list_local_zips(trip_zips)]
    assert months == sorted(months) and len(months) >= 2


def test_extract_streams_every_csv_part(trip_zips, tmp_path):
    zip_path = sorted(trip_zips.glob("*.zip"))[0]
    with zipfile.ZipFile(zip_path) as archive:
        expected = sorted(n.rsplit("/", 1)[-1] for n in archive.namelist() if n.endswith(".csv"))
    parts = extract_csv_parts(zip_path, tmp_path / "out")
    assert sorted(p.name for p in parts) == expected
    assert all(p.stat().st_size > 0 for p in parts)


def _row_counts(settings):
    con = duckdb.connect(str(settings.warehouse_path), read_only=True)
    try:
        return dict(con.execute("SELECT source_month, count(*) FROM raw.trips GROUP BY 1").fetchall())
    finally:
        con.close()


def test_load_is_idempotent_per_month(settings, trip_zips):
    first = trips_loader.run(settings, source_dir=trip_zips)
    counts = _row_counts(settings)
    assert first == sum(counts.values()) > 0

    # Unchanged files are skipped.
    assert trips_loader.run(settings, source_dir=trip_zips) == 0
    # A forced reload replaces the month instead of appending to it.
    month = sorted(counts)[0]
    trips_loader.run(settings, months=[month], force=True, source_dir=trip_zips)
    assert _row_counts(settings) == counts


def test_quick_mode_loads_only_newest_months(settings, trip_zips):
    trips_loader.run(dataclasses.replace(settings, trips_months=1), source_dir=trip_zips)
    assert list(_row_counts(settings)) == ["2026-05"]


def test_raw_columns_stay_text(settings, trip_zips):
    trips_loader.run(settings, source_dir=trip_zips)
    con = duckdb.connect(str(settings.warehouse_path), read_only=True)
    try:
        types = dict(
            con.execute(
                "SELECT column_name, data_type FROM information_schema.columns WHERE table_name = 'trips'"
            ).fetchall()
        )
    finally:
        con.close()
    assert all(types[c] == "VARCHAR" for c in trips_loader.TRIP_COLUMNS)


def test_changed_header_fails_loudly(settings, trip_zips, tmp_path):
    zip_path = sorted(trip_zips.glob("*.zip"))[0]
    parts = extract_csv_parts(zip_path, tmp_path / "parts")
    broken = tmp_path / "broken.csv"
    lines = parts[0].read_text(encoding="utf-8").splitlines()
    broken.write_text(
        "\n".join([lines[0].replace("start_station_id", "start_id")] + lines[1:3]), encoding="utf-8"
    )
    con = duckdb.connect(str(tmp_path / "w.duckdb"))
    trips_loader.ensure_raw_tables(con)
    with pytest.raises(ValueError, match="missing columns"):
        trips_loader.load_month(con, RemoteZip("2026-04", "x.zip", 1, 1), [broken])
    assert con.execute("SELECT count(*) FROM raw.trips").fetchone()[0] == 0


def test_gcs_mode_reports_missing_settings(settings):
    with pytest.raises(RuntimeError, match="TRIPS_BUCKET"):
        trips_loader.run(settings)
