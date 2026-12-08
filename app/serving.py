"""Read-only access to `serving.duckdb`, the only data the dashboard sees.

Each query opens the file read-only, runs, and closes it, so the scheduler can
swap in a new version at any time. If the file is being replaced at that
instant the open is retried. A missing file or table means the pipeline has
not published that mart yet; callers get None and show that state.
"""

from __future__ import annotations

import logging
import os
import time
from pathlib import Path

import duckdb
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[1]
log = logging.getLogger("dashboard.serving")


def serving_path() -> Path:
    path = Path(os.environ.get("SERVING_PATH") or REPO_ROOT / "data" / "serving" / "serving.duckdb")
    return path if path.is_absolute() else REPO_ROOT / path


def query(sql: str, params: list | None = None) -> pd.DataFrame | None:
    """Run one query; None if the serving file or a table in it does not exist yet."""
    path = serving_path()
    if not path.exists():
        return None
    for attempt in range(5):
        try:
            con = duckdb.connect(str(path), read_only=True)
        except duckdb.IOException:
            time.sleep(0.2 * (attempt + 1))  # file swapped or locked mid-open
            continue
        try:
            return con.execute(sql, params or []).df()
        except duckdb.CatalogException as exc:
            log.warning("table not published yet: %s", exc)
            return None
        finally:
            con.close()
    log.error("could not open %s after retries", path)
    return None


def table(name: str, order_by: str | None = None, limit: int | None = None) -> pd.DataFrame | None:
    """Select a whole published mart (names come from code, never from user input)."""
    sql = f'SELECT * FROM "{name}"'
    if order_by:
        sql += f" ORDER BY {order_by}"
    if limit:
        sql += f" LIMIT {int(limit)}"
    return query(sql)
