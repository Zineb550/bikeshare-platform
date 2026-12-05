"""DuckDB warehouse connections.

DuckDB allows a single writer per database file. Only the scheduler (and
the loaders it calls, in the same process, one after the other) opens the
warehouse for writing. Each loader opens a connection, does its work and
closes it before dbt runs, so dbt can take the file next.
"""

from __future__ import annotations

from pathlib import Path

import duckdb

from common.config import Settings


def connect_warehouse(settings: Settings, read_only: bool = False) -> duckdb.DuckDBPyConnection:
    """Open the warehouse with the configured memory limit and spill directory."""
    settings.warehouse_path.parent.mkdir(parents=True, exist_ok=True)
    spill_dir = settings.data_dir / "tmp" / "duckdb_spill"
    spill_dir.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(settings.warehouse_path), read_only=read_only)
    con.execute(f"SET memory_limit = '{settings.duckdb_memory_limit}'")
    con.execute(f"SET threads = {int(settings.duckdb_threads)}")
    con.execute(f"SET temp_directory = '{spill_dir.as_posix()}'")
    # Results must not depend on the host's time zone: all session maths is in UTC.
    con.execute("SET TimeZone = 'UTC'")
    # Insertion order is irrelevant for our loads and keeping it costs memory.
    con.execute("SET preserve_insertion_order = false")
    return con


def as_sql_path(path: Path) -> str:
    """Forward-slash path, safe inside a single-quoted DuckDB string literal."""
    return path.as_posix().replace("'", "''")
