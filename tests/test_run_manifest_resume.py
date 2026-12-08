"""Retomada de run — manifesto, config_sha256 e runs sucessoras."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from modules.scrapers.campaign.loader import (
    probe_run_manifest,
    resume_preflight_exit_code,
    write_run_manifest,
)
from modules.scrapers.scripts.historical_collection_backlog import (
    _fork_successor_run,
    prepare_job_run_identity,
)


def test_probe_missing_manifest_clean_dir(tmp_path: Path) -> None:
    run_root = tmp_path / "run_a"
    run_root.mkdir()
    status, manifest = probe_run_manifest(run_root)
    assert status == "missing"
    assert manifest is None


def test_probe_corrupt_manifest(tmp_path: Path) -> None:
    run_root = tmp_path / "run_b"
    run_root.mkdir()
    (run_root / "run_manifest.json").write_text("{not-json", encoding="utf-8")
    status, _ = probe_run_manifest(run_root)
    assert status == "corrupt"


def test_probe_missing_with_artifacts(tmp_path: Path) -> None:
    run_root = tmp_path / "run_c"
    run_root.mkdir()
    (run_root / "attempts.jsonl").write_text("{}\n", encoding="utf-8")
    status, _ = probe_run_manifest(run_root)
    assert status == "missing_with_artifacts"


def test_resume_preflight_config_mismatch_returns_4(tmp_path: Path) -> None:
    run_root = tmp_path / "run_d"
    run_root.mkdir()
    (run_root / "run_manifest.json").write_text(
        json.dumps({"campaign_id": "c1", "config_sha256": "old", "run_id": "run_d"}),
        encoding="utf-8",
    )
    assert (
        resume_preflight_exit_code(
            run_root, campaign_id="c1", config_sha256="new"
        )
        == 4
    )


def test_fork_successor_run_updates_job() -> None:
    job = {"run_id": "wave_base", "job_id": "x::2022-Q2::r"}
    _fork_successor_run(
        job,
        prior_config_sha256="oldsha",
        config_sha256="newsha",
        reason="config_sha256_incompatible",
    )
    assert job["run_id"].startswith("wave_base_succ_b13_")
    assert job["campaign_revision"] == "b13_20261208"
    assert job["run_lineage"][0]["predecessor_run_id"] == "wave_base"


def test_prepare_job_blocked_on_corrupt_manifest(tmp_path: Path, monkeypatch) -> None:
    run_id = "wave_corrupt"
    run_root = tmp_path / "data/campaigns/sabesp_expansao_2026/scrapers/runs" / run_id
    run_root.mkdir(parents=True)
    (run_root / "run_manifest.json").write_text("xxx", encoding="utf-8")

    def fake_sha(job):  # noqa: ARG001
        return "sha"

    monkeypatch.setattr(
        "modules.scrapers.scripts.historical_collection_backlog._job_config_sha256",
        fake_sha,
    )
    monkeypatch.setattr(
        "modules.scrapers.scripts.historical_collection_backlog._job_run_root",
        lambda job: run_root,
    )
    job = {
        "run_id": run_id,
        "config": "configs/campaigns/sabesp_expansao_2026/campaign.yaml",
        "execution_state": "queued",
        "coverage_state": "pending",
    }
    err = prepare_job_run_identity(job)
    assert err == "manifest_corrupt"
    assert job["execution_state"] == "failed"