"""Load collected GBFS files into the raw layer of the warehouse.

The collector writes one gzipped JSON file per fetch under
`data/raw/gbfs/<feed>/dt=YYYY-MM-DD/<feed>_<YYYYMMDDTHHMMSSZ>.json.gz` and never
touches the warehouse. This loader, run by the scheduler every 5 minutes,
picks up every file not yet listed in `raw.gbfs_loaded_files` and flattens it
to one row per station (or region, or plan) in `raw.gbfs_<feed>`.

Values are kept exactly as received (JSON numbers stay numbers, ids stay
strings, nothing is filtered); the fetch time parsed from the file name, the
feed-level `last_updated`, `source_file` and `loaded_at` are added. Rows and
their manifest entry are written in one transaction, so a crash can never
leave a file half-loaded and re-running the loader never duplicates rows.
Snapshots that appear twice (two collectors overlapping during a switch) are
removed in dbt staging on `station_id + last_updated`.

Usage: python -m loaders.gbfs_loader
"""

from __future__ import annotations

import logging
from pathlib import Path

import duckdb

from common.config import Settings, load_settings
from common.logging_setup import setup_logging
from common.warehouse import as_sql_path, connect_warehouse

log = logging.getLogger("gbfs_loader")

# Per feed: the JSON list under `data` and the fields kept from each element.
# Types follow the JSON payload (GBFS 1.1 as served by Citi Bike / Lyft).
FEEDS: dict[str, tuple[str, dict[str, str]]] = {
    "station_status": (
        "stations",
        {
            "station_id": "VARCHAR",
            "legacy_id": "VARCHAR",
            "num_bikes_available": "BIGINT",
            "num_ebikes_available": "BIGINT",
            "num_bikes_disabled": "BIGINT",
            "num_docks_available": "BIGINT",
            "num_docks_disabled": "BIGINT",
            "num_scooters_available": "BIGINT",
            "num_scooters_unavailable": "BIGINT",
            "is_installed": "BIGINT",
            "is_renting": "BIGINT",
            "is_returning": "BIGINT",
            "eightd_has_available_keys": "BOOLEAN",
            "last_reported": "BIGINT",
        },
    ),
    "station_information": (
        "stations",
        {
            "station_id": "VARCHAR",
            "external_id": "VARCHAR",
            "short_name": "VARCHAR",
            "name": "VARCHAR",
            "lat": "DOUBLE",
            "lon": "DOUBLE",
            "capacity": "BIGINT",
            "region_id": "VARCHAR",
            "station_type": "VARCHAR",
            "has_kiosk": "BOOLEAN",
            "electric_bike_surcharge_waiver": "BOOLEAN",
        },
    ),
    "system_regions": (
        "regions",
        {"region_id": "VARCHAR", "name": "VARCHAR"},
    ),
    "system_pricing_plans": (
        "plans",
        {
            "plan_id": "VARCHAR",
            "name": "VARCHAR",
            "currency": "VARCHAR",
            "price": "VARCHAR",
            "is_taxable": "BOOLEAN",
            "description": "VARCHAR",
        },
    ),
}
BATCH_FILES = 200  # bounds memory when catching up on a long backlog


def ensure_raw_tables(con: duckdb.DuckDBPyConnection) -> None:
    con.execute("CREATE SCHEMA IF NOT EXISTS raw")
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS raw.gbfs_loaded_files (
            source_file VARCHAR PRIMARY KEY,
            feed VARCHAR NOT NULL,
            rows_loaded BIGINT NOT NULL,
            loaded_at TIMESTAMPTZ NOT NULL
        )"""
    )
    for feed, (_, fields) in FEEDS.items():
        columns = ",\n".join(f"{name} {sql_type}" for name, sql_type in fields.items())
        con.execute(
            f"""
            CREATE TABLE IF NOT EXISTS raw.gbfs_{feed} (
                {columns},
                feed_last_updated BIGINT,
                feed_ttl BIGINT,
                feed_version VARCHAR,
                fetched_at_utc TIMESTAMP NOT NULL,
                source_file VARCHAR NOT NULL,
                loaded_at TIMESTAMPTZ NOT NULL
            )"""
        )


def relative_name(path: Path, root: Path) -> str:
    """Stable file identifier: path below the GBFS root, forward slashes."""
    return path.relative_to(root).as_posix()


def find_new_files(con: duckdb.DuckDBPyConnection, root: Path, feed: str) -> list[Path]:
    """Complete files of `feed` that are not in the manifest yet, oldest first.

    Temporary files (`.name.tmp`) written by the collector are skipped; the
    collector renames them atomically once complete.
    """
    loaded = {
        row[0]
        for row in con.execute(
            "SELECT source_file FROM raw.gbfs_loaded_files WHERE feed = ?", [feed]
        ).fetchall()
    }
    candidates = sorted((root / feed).glob("dt=*/*.json.gz"))
    return [p for p in candidates if not p.name.startswith(".") and relative_name(p, root) not in loaded]


def load_files(con: duckdb.DuckDBPyConnection, root: Path, feed: str, files: list[Path]) -> int:
    """Flatten `files` into raw.gbfs_<feed> and the manifest in one transaction."""
    list_key, fields = FEEDS[feed]
    element_type = "STRUCT(" + ", ".join(f'"{n}" {t}' for n, t in fields.items()) + ")"
    file_list = ", ".join(f"'{as_sql_path(p)}'" for p in files)
    root_prefix = as_sql_path(root).rstrip("/") + "/"
    field_select = ", ".join(f"item.{name}" for name in fields)
    con.execute("BEGIN TRANSACTION")
    try:
        con.execute(
            f"""
            CREATE OR REPLACE TEMP TABLE gbfs_batch AS
            SELECT
                replace(replace(filename, '\\', '/'), '{root_prefix}', '') AS source_file,
                last_updated AS feed_last_updated,
                ttl AS feed_ttl,
                version AS feed_version,
                strptime(regexp_extract(filename, '_(\\d{{8}}T\\d{{6}})Z\\.json\\.gz$', 1), '%Y%m%dT%H%M%S')
                    AS fetched_at_utc,
                data.{list_key} AS items
            FROM read_json([{file_list}],
                           columns={{last_updated: 'BIGINT', ttl: 'BIGINT', version: 'VARCHAR',
                                     data: 'STRUCT({list_key} {element_type}[])'}},
                           filename=true, format='auto', compression='gzip')
            """
        )
        before = con.execute(f"SELECT count(*) FROM raw.gbfs_{feed}").fetchone()[0]
        con.execute(
            f"""
            INSERT INTO raw.gbfs_{feed}
            SELECT {field_select}, feed_last_updated, feed_ttl, feed_version, fetched_at_utc, source_file, now()
            FROM (SELECT *, unnest(items) AS item FROM gbfs_batch)
            """
        )
        rows = con.execute(f"SELECT count(*) FROM raw.gbfs_{feed}").fetchone()[0] - before
        con.execute(
            """
            INSERT INTO raw.gbfs_loaded_files
            SELECT source_file, ?, coalesce(len(items), 0), now() FROM gbfs_batch
            """,
            [feed],
        )
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    return rows


def run(settings: Settings) -> int:
    """Load every new GBFS file of every feed. Return the number of rows added."""
    root = settings.raw_gbfs_dir
    total = 0
    con = connect_warehouse(settings)
    try:
        ensure_raw_tables(con)
        for feed in FEEDS:
            files = find_new_files(con, root, feed)
            for start in range(0, len(files), BATCH_FILES):
                batch = files[start : start + BATCH_FILES]
                rows = load_files(con, root, feed, batch)
                total += rows
                log.info("loaded feed=%s files=%d rows=%d", feed, len(batch), rows)
    finally:
        con.close()
    return total


def main() -> None:
    settings = load_settings()
    setup_logging("gbfs_loader", settings.log_dir)
    run(settings)


if __name__ == "__main__":
    main()
