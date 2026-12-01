import json
import multiprocessing
from pathlib import Path

import pytest

from modules.scrapers.cli.matrix_run import (
    acquire_run_lock,
    load_completed_cells,
    merge_matrix_summaries,
    release_run_lock,
)


def test_load_completed_cells_requires_report(tmp_path: Path) -> None:
    run = tmp_path / "run"
    reports = tmp_path / "reports"
    reports.mkdir()
    attempts = run / "attempts.jsonl"
    run.mkdir()
    attempts.write_text(
        json.dumps({"site": "a", "since": "2022-01-01", "until": "2022-01-31", "status": "ok"})
        + "\n",
        encoding="utf-8",
    )
    without = load_completed_cells(attempts, reports_dir=reports, require_cell_reports=True)
    assert without == set()
    (reports / "a_2022-01-01_2022-01-31.json").write_text(
        json.dumps({"status": "ok", "added_rows": 1}),
        encoding="utf-8",
    )
    with_report = load_completed_cells(attempts, reports_dir=reports, require_cell_reports=True)
    assert with_report == {("a", "2022-01-01", "2022-01-31")}


def test_merge_matrix_summaries_keeps_other_sites() -> None:
    existing = {
        "entries": [
            {"site": "g1", "since": "2022-01-01", "until": "2022-01-31", "status": "ok"},
        ]
    }
    partial = {
        "run_id": "x",
        "entries": [
            {"site": "valor", "since": "2022-01-01", "until": "2022-01-31", "status": "ok"},
        ],
    }
    merged = merge_matrix_summaries(existing, partial)
    sites = {e["site"] for e in merged["entries"]}
    assert sites == {"g1", "valor"}


def _lock_worker(run_root: str, token: int) -> int:
    root = Path(run_root)
    try:
        acquire_run_lock(root, "t", campaign_id="c", config_sha256="h")
        return token
    except SystemExit:
        return -1


def test_acquire_run_lock_exclusive(tmp_path: Path) -> None:
    run_root = tmp_path / "run"
    handle = acquire_run_lock(run_root, "test", campaign_id="c", config_sha256="x")
    ctx = multiprocessing.get_context("spawn")
    with ctx.Pool(1) as pool:
        result = pool.apply(_lock_worker, (str(run_root), 1))
    assert result == -1
    release_run_lock(handle)
    with ctx.Pool(1) as pool:
        result = pool.apply(_lock_worker, (str(run_root), 2))
    assert result == 2