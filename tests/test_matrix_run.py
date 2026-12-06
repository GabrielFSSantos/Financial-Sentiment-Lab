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
        json.dumps(
            {
                "status": "ok",
                "added_rows": 1,
                "coverage_status": "complete_for_defined_routes",
            }
        ),
        encoding="utf-8",
    )
    with_report = load_completed_cells(attempts, reports_dir=reports, require_cell_reports=True)
    assert with_report == {("a", "2022-01-01", "2022-01-31")}


def test_partial_coverage_not_completed(tmp_path: Path) -> None:
    run = tmp_path / "run"
    reports = tmp_path / "reports"
    reports.mkdir()
    run.mkdir()
    attempts = run / "attempts.jsonl"
    attempts.write_text(
        json.dumps({"site": "a", "since": "2022-01-01", "until": "2022-01-31", "status": "ok"})
        + "\n",
        encoding="utf-8",
    )
    (reports / "a_2022-01-01_2022-01-31.json").write_text(
        json.dumps(
            {
                "status": "ok",
                "added_rows": 0,
                "coverage_status": "no_candidates_found",
            }
        ),
        encoding="utf-8",
    )
    assert load_completed_cells(attempts, reports_dir=reports) == set()


def test_merge_skipped_resume_does_not_wipe_detail() -> None:
    existing = {
        "entries": [
            {
                "site": "ab",
                "since": "2024-01-01",
                "until": "2024-01-31",
                "status": "ok",
                "added_rows": 0,
                "discovery": {"routes_exhausted": False},
            }
        ]
    }
    partial = {
        "entries": [
            {
                "site": "ab",
                "since": "2024-01-01",
                "until": "2024-01-31",
                "status": "skipped_resume",
            }
        ]
    }
    merged = merge_matrix_summaries(existing, partial)
    row = merged["entries"][0]
    assert row.get("discovery")
    assert row["status"] == "ok"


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


def test_remote_lock_not_cleared_by_local_pid(tmp_path: Path, monkeypatch) -> None:
    run_root = tmp_path / "run"
    lock = run_root / ".run.lock"
    run_root.mkdir()
    lock.write_text(
        json.dumps(
            {
                "run_id": "remote",
                "pid": 99999,
                "host": "Afrodite",
                "lock_token": "abc",
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr("modules.scrapers.cli.matrix_run._hostname", lambda: "WSL-Local")
    with pytest.raises(SystemExit, match="outro host"):
        acquire_run_lock(run_root, "remote")


def test_release_refuses_when_file_has_token_but_handle_lacks(tmp_path: Path) -> None:
    run_root = tmp_path / "run"
    run_root.mkdir()
    lock = run_root / ".run.lock"
    lock.write_text(
        json.dumps({"pid": 1, "host": "localhost", "lock_token": "abc"}),
        encoding="utf-8",
    )
    release_run_lock(run_root)
    assert lock.is_file()


def test_release_requires_matching_token(tmp_path: Path) -> None:
    run_root = tmp_path / "run"
    handle = acquire_run_lock(run_root, "t", campaign_id="c", config_sha256="x")
    lock = run_root / ".run.lock"
    meta = json.loads(lock.read_text(encoding="utf-8"))
    meta["lock_token"] = "other"
    lock.write_text(json.dumps(meta), encoding="utf-8")
    release_run_lock(handle)
    assert lock.is_file()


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