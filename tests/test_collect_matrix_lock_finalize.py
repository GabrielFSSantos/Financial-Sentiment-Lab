"""Lock permanece até gravar matrix_summary."""

import json
import multiprocessing
from pathlib import Path

import pytest

from modules.scrapers.cli.matrix_run import acquire_run_lock, atomic_write_json, release_run_lock

_LOCK_ACQUIRED = "lock_acquired"
_RELEASE_DONE = "release_done"


def _slow_finalize_child(
    run_root: Path,
    run_id: str,
    lock_ready: multiprocessing.synchronize.Event,
    allow_finalize: multiprocessing.synchronize.Event,
    errors: multiprocessing.Queue,
) -> None:
    try:
        handle = acquire_run_lock(run_root, run_id, campaign_id="c", config_sha256="x")
    except SystemExit as exc:
        errors.put(f"child failed to acquire lock: {exc}")
        return
    lock_ready.set()
    try:
        if not allow_finalize.wait(timeout=30):
            errors.put("child timed out waiting for finalize authorization")
            return
        atomic_write_json(
            run_root / "matrix_summary.json",
            {"run_id": run_id, "entries": [], "cells_logged": 0},
        )
    finally:
        release_run_lock(handle)
        release_done = run_root / ".child_released"
        release_done.write_text("ok", encoding="utf-8")


def test_second_acquire_blocked_while_first_finalizing(tmp_path: Path) -> None:
    ctx = multiprocessing.get_context("spawn")
    run_root = tmp_path / "run"
    run_id = "finalize_test"
    lock_ready = ctx.Event()
    allow_finalize = ctx.Event()
    errors: multiprocessing.Queue = ctx.Queue()

    proc = ctx.Process(
        target=_slow_finalize_child,
        args=(run_root, run_id, lock_ready, allow_finalize, errors),
    )
    proc.start()
    assert lock_ready.wait(timeout=10), "subprocesso não sinalizou lock adquirido"
    while not errors.empty():
        pytest.fail(errors.get_nowait())

    with pytest.raises(SystemExit):
        acquire_run_lock(run_root, run_id)

    allow_finalize.set()
    proc.join(timeout=15)
    assert proc.exitcode == 0, f"subprocess exitcode={proc.exitcode}"
    assert (run_root / ".child_released").is_file()

    lock = run_root / ".run.lock"
    assert not lock.is_file()
    summary = json.loads((run_root / "matrix_summary.json").read_text(encoding="utf-8"))
    assert summary["run_id"] == run_id