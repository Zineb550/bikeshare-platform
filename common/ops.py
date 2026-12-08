"""Operational metadata in Postgres (schema `ops`).

Pipeline jobs, collector fetches, dbt test results and data freshness are
written here so Grafana can show run history, failures and alerts.

Postgres is optional by design: the collector must keep running when it is
absent (host mode) or temporarily down. Every method therefore swallows
database errors, logs them, and retries the connection at most once per
`RECONNECT_SECONDS`. Losing an ops record is acceptable; losing raw data or
crashing a job because monitoring is down is not.
"""

from __future__ import annotations

import logging
import time
import traceback
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Iterator

log = logging.getLogger(__name__)

RECONNECT_SECONDS = 60


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class OpsStore:
    """Thin, failure-tolerant writer for the `ops` schema."""

    def __init__(self, url: str) -> None:
        self.url = url
        self._conn = None
        self._last_attempt = 0.0

    @property
    def enabled(self) -> bool:
        return bool(self.url)

    def _connection(self):
        if not self.url:
            return None
        if self._conn is not None and not self._conn.closed:
            return self._conn
        if time.monotonic() - self._last_attempt < RECONNECT_SECONDS:
            return None
        self._last_attempt = time.monotonic()
        try:
            import psycopg  # imported lazily: the host collector runs without it

            self._conn = psycopg.connect(self.url, autocommit=True, connect_timeout=5)
            log.info("connected to ops database")
        except Exception as exc:  # noqa: BLE001 - monitoring must never break the job
            log.warning("ops database unavailable, continuing without it: %s", exc)
            self._conn = None
        return self._conn

    def _execute(self, sql: str, params: tuple | list = (), many: bool = False) -> Any:
        conn = self._connection()
        if conn is None:
            return None
        try:
            with conn.cursor() as cur:
                if many:
                    cur.executemany(sql, params)
                    return None
                cur.execute(sql, params)
                return cur.fetchone() if cur.description else None
        except Exception as exc:  # noqa: BLE001
            log.warning("ops write failed: %s", exc)
            try:
                conn.close()
            except Exception:  # noqa: BLE001
                pass
            self._conn = None
            return None

    def start_run(self, job: str, started_at: datetime) -> int | None:
        row = self._execute(
            "INSERT INTO ops.pipeline_runs (job, started_at, status) VALUES (%s, %s, 'running') RETURNING run_id",
            (job, started_at),
        )
        return row[0] if row else None

    def finish_run(
        self,
        run_id: int | None,
        job: str,
        started_at: datetime,
        status: str,
        rows: int | None,
        error: str | None,
    ) -> None:
        ended_at = utc_now()
        duration = (ended_at - started_at).total_seconds()
        if run_id is None:
            # Start was not recorded (database came back mid-job): insert the full row.
            self._execute(
                "INSERT INTO ops.pipeline_runs (job, started_at, ended_at, status, duration_seconds, rows_affected, error)"
                " VALUES (%s, %s, %s, %s, %s, %s, %s)",
                (job, started_at, ended_at, status, duration, rows, error),
            )
            return
        self._execute(
            "UPDATE ops.pipeline_runs SET ended_at=%s, status=%s, duration_seconds=%s, rows_affected=%s, error=%s"
            " WHERE run_id=%s",
            (ended_at, status, duration, rows, error, run_id),
        )

    def record_fetch(
        self,
        feed: str,
        fetched_at: datetime,
        status: str,
        latency_ms: float | None,
        bytes_received: int | None,
        stations: int | None,
        feed_last_updated: int | None,
        saved_file: str | None,
        error: str | None,
    ) -> None:
        self._execute(
            "INSERT INTO ops.collector_fetches (feed, fetched_at, status, latency_ms, bytes_received, stations,"
            " feed_last_updated, saved_file, error) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (
                feed,
                fetched_at,
                status,
                latency_ms,
                bytes_received,
                stations,
                feed_last_updated,
                saved_file,
                error,
            ),
        )

    def record_dbt_results(self, run_id: int | None, invocation: str, results: list[dict]) -> None:
        if not results:
            return
        self._execute(
            "INSERT INTO ops.dbt_test_results (run_id, invocation, recorded_at, unique_id, resource_type, status,"
            " failures, execution_seconds, message) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
            [
                (
                    run_id,
                    invocation,
                    utc_now(),
                    r["unique_id"],
                    r["resource_type"],
                    r["status"],
                    r.get("failures"),
                    r.get("execution_time"),
                    (r.get("message") or "")[:2000],
                )
                for r in results
            ],
            many=True,
        )

    def record_freshness(self, rows: list[tuple[str, datetime | None]]) -> None:
        """Upsert the latest data timestamp per source (one row per source)."""
        self._execute(
            "INSERT INTO ops.data_freshness (source, latest_data_at, checked_at) VALUES (%s, %s, %s)"
            " ON CONFLICT (source) DO UPDATE SET latest_data_at = EXCLUDED.latest_data_at,"
            " checked_at = EXCLUDED.checked_at",
            [(source, latest, utc_now()) for source, latest in rows],
            many=True,
        )

    def replace_stale_stations(self, rows: list[tuple]) -> None:
        """Replace the list of stations whose last_reported is stale (latest snapshot only).

        Delete and insert run in one transaction so Grafana never sees an empty list
        between the two statements.
        """
        conn = self._connection()
        if conn is None:
            return
        try:
            with conn.transaction(), conn.cursor() as cur:
                cur.execute("DELETE FROM ops.stale_stations")
                if rows:
                    cur.executemany(
                        "INSERT INTO ops.stale_stations (station_key, station_name, last_reported_at_utc,"
                        " minutes_since_last_report, recorded_at) VALUES (%s, %s, %s, %s, now())",
                        rows,
                    )
        except Exception as exc:  # noqa: BLE001
            log.warning("ops write failed: %s", exc)
            self._conn = None


@dataclass
class RunContext:
    """Mutable holder a job fills in while it runs (rows affected, extra detail)."""

    job: str
    run_id: int | None = None
    rows: int | None = None
    extra: dict = field(default_factory=dict)


@contextmanager
def track_run(ops: OpsStore, job: str) -> Iterator[RunContext]:
    """Record one job execution in `ops.pipeline_runs`, success or failure.

    The exception is re-raised so the caller (the scheduler) decides how to
    react; the run row is always closed first.
    """
    started_at = utc_now()
    ctx = RunContext(job=job, run_id=ops.start_run(job, started_at))
    log.info("job started job=%s", job)
    try:
        yield ctx
    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}\n{traceback.format_exc(limit=5)}"
        ops.finish_run(ctx.run_id, job, started_at, "failed", ctx.rows, error[:4000])
        log.error("job failed job=%s error=%s", job, exc)
        raise
    ops.finish_run(ctx.run_id, job, started_at, "success", ctx.rows, None)
    log.info(
        "job finished job=%s rows=%s seconds=%.1f", job, ctx.rows, (utc_now() - started_at).total_seconds()
    )
