"""The scheduler: the only process that writes to the DuckDB warehouse.

Jobs run one after the other in this single process, so two writers can
never collide. Every job is recorded in Postgres `ops.pipeline_runs`; a job
that fails is logged and recorded, and the scheduler carries on with the
next one.

Startup:      pricing fetch, weather load, trips load, GBFS load, full dbt build, publish, dbt docs
Every 5 min:  GBFS load, dbt build of live models and their descendants, publish
Every hour:   weather load, dbt build of weather models and their descendants, publish
Daily:        pricing fetch, trips load (only new or changed months), GBFS load, full dbt build, publish, dbt docs

Usage: python -m scheduler.main [--once]
"""

from __future__ import annotations

import argparse
import logging
import time
from typing import Callable

import schedule

from common.config import Settings, load_settings
from common.logging_setup import setup_logging
from common.ops import OpsStore, track_run
from loaders import gbfs_loader, pricing_fetcher, trips_loader, weather_loader
from scheduler.dbt_runner import run_dbt
from scheduler.publish import export_ops_metrics, publish

log = logging.getLogger("scheduler")

# Trip-history models (tag trips) are descendants of GBFS station data through the
# station match, but only change when trips are reloaded: the daily build covers them.
LIVE_SELECTION = ["--select", "tag:live+", "--exclude", "tag:trips", "--indirect-selection", "cautious"]
WEATHER_SELECTION = ["--select", "tag:weather+", "--indirect-selection", "cautious"]
FULL_SELECTION: list[str] = []
DAILY_RUN_AT_UTC = "08:30"  # 03:30 in New York in winter, 04:30 in summer: lowest demand


class Scheduler:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.ops = OpsStore(settings.ops_db_url)

    def run_job(self, job: str, func: Callable[[], int | None]) -> bool:
        """Run one step under ops tracking. Return True on success; never raise."""
        try:
            with track_run(self.ops, job) as ctx:
                ctx.rows = func()
            return True
        except Exception:  # noqa: BLE001 - recorded by track_run; the scheduler must go on
            return False

    def build_and_publish(self, job: str, selection: list[str]) -> None:
        """dbt build, record node results, then publish if every model built.

        Failed data tests mark the job as failed (Grafana alerts on it) but do not
        block publishing: the marts that were built are still the best data
        available, and each dashboard page shows its as-of time.
        """
        result = None
        try:
            with track_run(self.ops, job) as ctx:
                result = run_dbt(self.settings, ["build", *selection])
                ctx.rows = result.models_built
                self.ops.record_dbt_results(ctx.run_id, job, result.nodes)
                if result.return_code == 2 or not result.nodes:
                    raise RuntimeError(f"dbt could not run (return code {result.return_code})")
                if result.failed_models or result.failed_tests:
                    raise RuntimeError(
                        f"dbt failures: models={result.failed_models} tests={result.failed_tests}"
                    )
        except Exception:  # noqa: BLE001 - recorded by track_run
            pass
        if result is None or result.return_code == 2 or not result.nodes or result.failed_models:
            log.warning("serving file not published after %s", job)
            return
        if self.run_job("publish_serving", lambda: publish(self.settings)):
            try:
                export_ops_metrics(self.settings, self.ops)
            except Exception as exc:  # noqa: BLE001
                log.warning("could not export ops metrics: %s", exc)

    def generate_docs(self) -> None:
        """Refresh the dbt documentation site (dbt/target) after a full build.

        Generating the catalog reads the warehouse, so it runs here, in the only
        process allowed to open it; `dbt docs serve` then only serves files.
        """

        def generate() -> int:
            result = run_dbt(self.settings, ["docs", "generate"])
            if result.return_code != 0:
                raise RuntimeError(f"dbt docs generate failed (return code {result.return_code})")
            return 0

        self.run_job("dbt_docs", generate)

    # --- jobs -------------------------------------------------------------
    def live_cycle(self) -> None:
        self.run_job("gbfs_load", lambda: gbfs_loader.run(self.settings))
        self.build_and_publish("dbt_build_live", LIVE_SELECTION)

    def weather_cycle(self) -> None:
        self.run_job("weather_load", lambda: weather_loader.run(self.settings))
        self.build_and_publish("dbt_build_weather", WEATHER_SELECTION)

    def daily_cycle(self) -> None:
        self.run_job("pricing_fetch", lambda: pricing_fetcher.run(self.settings))
        self.run_job("trips_load", lambda: trips_loader.run(self.settings))
        self.run_job("gbfs_load", lambda: gbfs_loader.run(self.settings))
        self.build_and_publish("dbt_build_full", FULL_SELECTION)
        self.generate_docs()

    def startup(self) -> None:
        log.info("startup sequence")
        self.run_job("pricing_fetch", lambda: pricing_fetcher.run(self.settings))
        self.run_job("weather_load", lambda: weather_loader.run(self.settings))
        self.run_job("trips_load", lambda: trips_loader.run(self.settings))
        # GBFS last, just before the build: the trips load can take minutes and the
        # freshness test compares the newest snapshot with the time of the build.
        self.run_job("gbfs_load", lambda: gbfs_loader.run(self.settings))
        self.build_and_publish("dbt_build_full", FULL_SELECTION)
        self.generate_docs()

    def serve_forever(self) -> None:
        schedule.every(5).minutes.do(self.live_cycle)
        schedule.every().hour.at(":07").do(self.weather_cycle)
        schedule.every().day.at(DAILY_RUN_AT_UTC).do(self.daily_cycle)
        log.info("schedule set: live every 5 min, weather hourly at :07, daily at %s UTC", DAILY_RUN_AT_UTC)
        while True:
            schedule.run_pending()
            time.sleep(5)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--once", action="store_true", help="run the startup sequence and exit")
    parser.add_argument("--skip-startup", action="store_true", help="go straight to the schedule")
    args = parser.parse_args()
    settings = load_settings()
    setup_logging("scheduler", settings.log_dir)
    scheduler = Scheduler(settings)
    if not args.skip_startup:
        scheduler.startup()
    if not args.once:
        scheduler.serve_forever()


if __name__ == "__main__":
    main()
