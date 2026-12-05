"""GBFS loader: values kept as received, one load per file, overlap left to staging."""

import shutil

import duckdb

from collector.gbfs_collector import save_raw
from loaders import gbfs_loader


def _query(settings, sql):
    con = duckdb.connect(str(settings.warehouse_path), read_only=True)
    try:
        return con.execute(sql).fetchall()
    finally:
        con.close()


def test_every_station_of_every_file_is_loaded_once(settings):
    files = sorted(settings.raw_gbfs_dir.glob("station_status/dt=*/*.json.gz"))
    first = gbfs_loader.run(settings)
    assert first > 0
    per_file = _query(settings, "SELECT count(DISTINCT source_file), count(*) FROM raw.gbfs_station_status")[
        0
    ]
    assert per_file[0] == len(files)
    # second run: nothing new
    assert gbfs_loader.run(settings) == 0


def test_fetch_time_comes_from_file_name(settings):
    gbfs_loader.run(settings)
    rows = _query(
        settings,
        "SELECT DISTINCT source_file, strftime(fetched_at_utc, '%Y%m%dT%H%M%SZ') FROM raw.gbfs_station_status",
    )
    assert rows and all(name.endswith(f"_{stamp}.json.gz") for name, stamp in rows)


def test_overlapping_collectors_produce_duplicate_raw_rows_only(settings):
    """Two collectors saving the same snapshot under two names: raw keeps both;
    stg_gbfs__station_status removes the duplicate on station_id + last_updated."""
    gbfs_loader.run(settings)
    original = sorted(settings.raw_gbfs_dir.glob("station_status/dt=*/*.json.gz"))[0]
    copy = original.with_name(
        original.name.replace("Z.json.gz", "").rsplit("_", 1)[0] + "_20991231T000000Z.json.gz"
    )
    shutil.copyfile(original, copy)
    added = gbfs_loader.run(settings)
    distinct = _query(
        settings,
        "SELECT count(*), count(DISTINCT (station_id, feed_last_updated)) FROM raw.gbfs_station_status",
    )[0]
    assert added > 0 and distinct[0] - distinct[1] == added


def test_half_written_files_are_ignored(settings):
    folder = sorted(settings.raw_gbfs_dir.glob("station_status/dt=*"))[0]
    (folder / ".station_status_20991231T000000Z.json.gz.tmp").write_bytes(b"partial")
    gbfs_loader.run(settings)  # must not fail on the temp file


def test_collector_layout_matches_loader(tmp_path):
    from datetime import datetime, timezone

    name = save_raw(
        str(tmp_path),
        "station_status",
        b'{"last_updated": 1}',
        datetime(2026, 12, 5, 13, 0, 7, tzinfo=timezone.utc),
    )
    assert name == "station_status_20261205T130007Z.json.gz"
    assert (tmp_path / "station_status" / "dt=2026-12-05" / name).exists()
