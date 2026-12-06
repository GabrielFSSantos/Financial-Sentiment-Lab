"""Lock permanece até gravar matrix_summary."""

import json
import multiprocessing
import time
from pathlib import Path

import pytest

from modules.scrapers.cli.matrix_run import acquire_run_lock, atomic_write_json, release_run_lock


def _slow_finalize_child(run_root: Path, run_id: str) -> None:
    handle = acquire_run_lock(run_root, run_id, campaign_id="c", config_sha256="x")
    try:
        time.sleep(0.6)
        atomic_write_json(
            run_root / "matrix_summary.json",
            {"run_id": run_id, "entries": [], "cells_logged": 0},
        )
    finally:
        release_run_lock(handle)


def test_second_acquire_blocked_while_first_finalizing(tmp_path: Path) -> None:
    run_root = tmp_path / "run"
    run_id = "finalize_test"
    proc = multiprocessing.Process(
        target=_slow_finalize_child,
        args=(run_root, run_id),
    )
    proc.start()
    time.sleep(0.15)
    with pytest.raises(SystemExit):
        acquire_run_lock(run_root, run_id)
    proc.join(timeout=5)
    assert not proc.is_alive()
    lock = run_root / ".run.lock"
    assert not lock.is_file()
    summary = json.loads((run_root / "matrix_summary.json").read_text(encoding="utf-8"))
    assert summary["run_id"] == run_id