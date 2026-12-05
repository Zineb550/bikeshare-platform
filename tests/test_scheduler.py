"""Scheduler logic: a failing job never stops the loop, dbt results are read, the swap retries."""

import json
from dataclasses import replace

import pytest

from common.ops import OpsStore
from scheduler import publish
from scheduler.dbt_runner import DbtResult, _read_run_results
from scheduler.main import LIVE_SELECTION, Scheduler


def test_failed_job_is_reported_not_raised(settings):
    scheduler = Scheduler(settings)

    def boom():
        raise RuntimeError("source down")

    assert scheduler.run_job("weather_load", boom) is False
    assert scheduler.run_job("weather_load", lambda: 3) is True


def test_ops_store_without_database_is_a_no_op():
    ops = OpsStore("")
    assert ops.enabled is False
    assert ops.start_run("job", None) is None  # nothing to write to, nothing raised


def test_run_results_are_split_into_models_and_tests(settings, tmp_path):
    settings = replace(settings, dbt_project_dir=tmp_path)
    (tmp_path / "target").mkdir()
    (tmp_path / "target" / "run_results.json").write_text(
        json.dumps(
            {
                "results": [
                    {"unique_id": "model.bikeshare.a", "status": "success", "execution_time": 1.0},
                    {"unique_id": "model.bikeshare.b", "status": "error", "execution_time": 1.0},
                    {"unique_id": "test.bikeshare.t1", "status": "fail", "failures": 3},
                    {"unique_id": "test.bikeshare.t2", "status": "pass", "failures": 0},
                ]
            }
        )
    )
    result = DbtResult(command=["build"], return_code=1, nodes=_read_run_results(settings))
    assert result.failed_models == ["model.bikeshare.b"]
    assert result.failed_tests == ["test.bikeshare.t1"]
    assert result.models_built == 1


def test_live_selection_leaves_trip_history_to_the_daily_build():
    assert "tag:live+" in LIVE_SELECTION and "tag:trips" in LIVE_SELECTION


def test_swap_retries_while_file_is_locked(tmp_path, monkeypatch):
    source, target = tmp_path / "new.duckdb", tmp_path / "serving.duckdb"
    source.write_text("new")
    target.write_text("old")
    calls = {"n": 0}
    real_replace = publish.os.replace

    def locked_twice(src, dst):
        calls["n"] += 1
        if calls["n"] <= 2:
            raise PermissionError("file in use")
        real_replace(src, dst)

    monkeypatch.setattr(publish.os, "replace", locked_twice)
    monkeypatch.setattr(publish, "SWAP_WAIT_SECONDS", 0)
    publish.atomic_replace(source, target)
    assert target.read_text() == "new" and calls["n"] == 3


def test_swap_gives_up_after_attempts(tmp_path, monkeypatch):
    def always_locked(src, dst):
        raise PermissionError("file in use")

    monkeypatch.setattr(publish.os, "replace", always_locked)
    monkeypatch.setattr(publish, "SWAP_WAIT_SECONDS", 0)
    with pytest.raises(PermissionError):
        publish.atomic_replace(tmp_path / "a", tmp_path / "b")
