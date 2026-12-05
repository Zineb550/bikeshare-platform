"""Publish mart tables from the warehouse into the small `serving.duckdb` file.

Streamlit never opens the warehouse: DuckDB allows one writer, and the
scheduler holds the warehouse for minutes during a full build. Instead, after
each build the marts are copied into a new file next to `serving.duckdb`,
which then replaces it with an atomic rename. Readers open the serving file
read-only for one query at a time, so they always see either the previous
or the new complete version.

On Windows a rename onto a file that a reader has open fails with a
permission error; the swap is retried for a few seconds, which is longer
than any dashboard query holds the file.

The two large fact tables (fct_station_status, fct_trips) are not published:
the dashboard only reads aggregated marts.
"""

from __future__ import annotations

import logging
import os
import time
from datetime import datetime, timezone
from pathlib import Path

import duckdb

from common.config import Settings
from common.ops import OpsStore
from common.warehouse import as_sql_path

log = logging.getLogger("publish")

EXCLUDED_TABLES = {"fct_station_status", "fct_trips"}
SWAP_ATTEMPTS = 40
SWAP_WAIT_SECONDS = 0.25


def build_serving_file(settings: Settings, target: Path) -> list[str]:
    """Copy every mart table into a fresh DuckDB file at `target`; return table names."""
    target.unlink(missing_ok=True)
    con = duckdb.connect(str(target))
    try:
        con.execute("SET TimeZone = 'UTC'")
        con.execute(f"ATTACH '{as_sql_path(settings.warehouse_path)}' AS wh (READ_ONLY)")
        tables = [
            row[0]
            for row in con.execute(
                "SELECT table_name FROM duckdb_tables() WHERE database_name = 'wh' AND schema_name = 'marts'"
                " ORDER BY table_name"
            ).fetchall()
        ]
        published = [t for t in tables if t not in EXCLUDED_TABLES]
        for table in published:
            con.execute(f'CREATE TABLE "{table}" AS SELECT * FROM wh.marts."{table}"')
        con.execute(
            "CREATE TABLE serving_meta AS SELECT ?::TIMESTAMP AS published_at_utc, ? AS tables_published",
            [datetime.now(timezone.utc).replace(tzinfo=None), len(published)],
        )
        con.execute("DETACH wh")
        con.execute("CHECKPOINT")
    finally:
        con.close()
    return published


def atomic_replace(source: Path, target: Path) -> None:
    """Rename `source` over `target`, retrying while a reader holds `target` (Windows)."""
    for attempt in range(1, SWAP_ATTEMPTS + 1):
        try:
            os.replace(source, target)
            return
        except PermissionError:
            if attempt == SWAP_ATTEMPTS:
                raise
            time.sleep(SWAP_WAIT_SECONDS)


def publish(settings: Settings) -> int:
    """Rebuild serving.duckdb from the marts. Return the number of tables published."""
    serving = settings.serving_path
    serving.parent.mkdir(parents=True, exist_ok=True)
    tmp = serving.with_name(serving.name + ".tmp")
    tables = build_serving_file(settings, tmp)
    tmp.with_name(tmp.name + ".wal").unlink(missing_ok=True)
    atomic_replace(tmp, serving)
    log.info("published tables=%d file=%s", len(tables), serving.name)
    return len(tables)


def export_ops_metrics(settings: Settings, ops: OpsStore) -> None:
    """Copy freshness and stale-station counts to Postgres for Grafana and alerts."""
    if not ops.enabled:
        return
    con = duckdb.connect(str(settings.serving_path), read_only=True)
    try:
        freshness = con.execute("SELECT source, latest_data_at_utc FROM mart_quality__freshness").fetchall()
        stale = con.execute(
            "SELECT station_key, station_name, last_reported_at_utc, minutes_since_last_report"
            " FROM mart_quality__stale_stations"
        ).fetchall()
    finally:
        con.close()
    ops.record_freshness(
        [(source, latest.replace(tzinfo=timezone.utc) if latest else None) for source, latest in freshness]
    )
    ops.replace_stale_stations(stale)
