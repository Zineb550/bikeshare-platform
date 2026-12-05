"""Run dbt as a subprocess and read its results.

dbt is invoked through the same Python interpreter (`python -m dbt.cli.main`)
so the venv and the Docker image behave the same. After each invocation,
`target/run_results.json` tells us which nodes failed; models and tests are
reported separately because the scheduler publishes the marts when every
model built, even if a data test failed (the failure is recorded and alerted
on, and the dashboard shows the as-of time, so nothing is hidden).
"""

from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
from dataclasses import dataclass, field

from common.config import Settings

log = logging.getLogger("dbt_runner")


@dataclass
class DbtResult:
    command: list[str]
    return_code: int
    nodes: list[dict] = field(default_factory=list)

    @property
    def failed_models(self) -> list[str]:
        return [
            n["unique_id"] for n in self.nodes if n["resource_type"] == "model" and n["status"] == "error"
        ]

    @property
    def failed_tests(self) -> list[str]:
        return [
            n["unique_id"]
            for n in self.nodes
            if n["resource_type"] == "test" and n["status"] in ("fail", "error")
        ]

    @property
    def models_built(self) -> int:
        return sum(1 for n in self.nodes if n["resource_type"] == "model" and n["status"] == "success")


def run_dbt(settings: Settings, args: list[str]) -> DbtResult:
    """Run `dbt <args>` in the dbt project and collect per-node results."""
    env = dict(os.environ)
    env["WAREHOUSE_PATH"] = str(settings.warehouse_path)
    env["DUCKDB_MEMORY_LIMIT"] = settings.duckdb_memory_limit
    env["DUCKDB_THREADS"] = str(settings.duckdb_threads)
    env["DBT_PROFILES_DIR"] = str(settings.dbt_project_dir)
    env.setdefault("DBT_SEND_ANONYMOUS_USAGE_STATS", "false")
    command = [sys.executable, "-m", "dbt.cli.main", *args]
    # A stale results file from the previous run must never be read as this run's.
    (settings.dbt_project_dir / "target" / "run_results.json").unlink(missing_ok=True)
    log.info("running dbt args=%s", " ".join(args))
    completed = subprocess.run(
        command,
        cwd=settings.dbt_project_dir,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    for line in completed.stdout.splitlines():
        if any(word in line for word in ("ERROR", "FAIL", "WARN", "Done.", "Completed", "Error")):
            log.info("dbt: %s", line.strip())
    if completed.returncode not in (0, 1):  # 2 = dbt could not run at all
        log.error("dbt crashed: %s", (completed.stderr or completed.stdout)[-2000:])
    return DbtResult(command=args, return_code=completed.returncode, nodes=_read_run_results(settings))


def _read_run_results(settings: Settings) -> list[dict]:
    path = settings.dbt_project_dir / "target" / "run_results.json"
    if not path.exists():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    nodes = []
    for result in data.get("results", []):
        unique_id = result.get("unique_id", "")
        nodes.append(
            {
                "unique_id": unique_id,
                "resource_type": unique_id.split(".", 1)[0],
                "status": result.get("status"),
                "failures": result.get("failures"),
                "execution_time": result.get("execution_time"),
                "message": result.get("message"),
            }
        )
    return nodes
