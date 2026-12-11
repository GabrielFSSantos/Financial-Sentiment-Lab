"""Backlog histórico — execução vs cobertura."""

from __future__ import annotations

import hashlib
import json
from contextlib import nullcontext
from pathlib import Path

import pytest

from modules.scrapers.scripts.historical_collection_backlog import (
    _MAX_ATTEMPTS_PER_JOB,
    _parse_source_caps,
    SourcePolicyError,
    apply_max_attempt_disposition,
    assess_run_coverage,
    atomic_save_backlog,
    balance_jobs_across_sources,
    clip_window_to_campaign,
    generate_jobs,
    infer_systematic_zero_row_suspensions,
    job_pass_kind,
    merge_generate_jobs,
    run_jobs,
    select_runnable_jobs,
    source_is_suspended,
    suspend_source,
    resume_source,
    assert_source_policy_readable,
    _recover_running_job_state,
    _backfill_backlog_identity,
    count_actionable_jobs,
    derive_running_job_status,
    reconcile_stale_local_running,
)


def test_clip_campaign_start_may_2022() -> None:
    assert clip_window_to_campaign("2022-04-01", "2022-04-30") is None
    out = clip_window_to_campaign("2022-04-01", "2022-05-15")
    assert out == ("2022-05-02", "2022-05-15")


def test_assess_exit_nonzero() -> None:
    r = assess_run_coverage(
        run_id="missing",
        source="x",
        since="2023-01-01",
        until="2023-01-31",
        exit_code=2,
    )
    assert r["coverage_state"] == "evidence_missing"
    assert r["operational_disposition"] == "needs_retry"


def test_assess_missing_summary() -> None:
    r = assess_run_coverage(
        run_id="wave_b_nonexistent_run",
        source="infomoney",
        since="2023-01-01",
        until="2023-01-31",
        exit_code=0,
    )
    assert r["coverage_state"] == "evidence_missing"


def test_atomic_save_and_corrupt(tmp_path: Path) -> None:
    path = tmp_path / "backlog.json"
    payload = {"schema_version": "historical_collection_backlog_v2", "jobs": []}
    atomic_save_backlog(path, payload, backup=False)
    assert path.is_file()
    with pytest.raises(ValueError):
        atomic_save_backlog(path, {"jobs": "bad"}, backup=False)


def test_generate_jobs_propagate_collection_round(monkeypatch) -> None:
    monkeypatch.setattr(
        "modules.scrapers.scripts.historical_collection_backlog.build_matrix",
        lambda **kwargs: {
            "cells": [
                {
                    "source": "mp_sp",
                    "year": 2023,
                    "month": 1,
                    "consolidated_state": "discovery_incomplete",
                    "future_period": False,
                }
            ],
            "matrix_cells_content_sha256": "deadbeef",
        },
    )
    monkeypatch.setattr(
        "modules.scrapers.scripts.historical_collection_backlog.load_execution_manifest",
        lambda *a, **k: {
            "collection_round": "full_recollection_b11",
            "campaign_revision": "b50_test",
        },
    )
    monkeypatch.setattr(
        "modules.scrapers.scripts.historical_collection_backlog.resolve_execution_manifest_path",
        lambda *a, **k: Path("/tmp/fake_manifest.json"),
    )
    monkeypatch.setattr(
        "modules.scrapers.scripts.historical_collection_backlog._execution_identity",
        lambda *a, **k: {
            "collection_round": "full_recollection_b11",
            "campaign_revision": "b50_test",
            "execution_manifest": "configs/fake.json",
            "execution_manifest_sha256": "abc123",
            "effective_until": "2026-12-31",
        },
    )
    payload = generate_jobs(
        year=2023,
        quarters=[1],
        sources={"mp_sp"},
        priority_quarters=["2023-Q1"],
        collection_round="full_recollection_b11",
    )
    assert payload["collection_round"] == "full_recollection_b11"
    job = payload["jobs"][0]
    assert job["collection_round"] == "full_recollection_b11"
    assert job["execution_manifest_sha256"] == "abc123"


def test_backfill_legacy_jobs_without_collection_round() -> None:
    data = {
        "schema_version": "historical_collection_backlog_v2",
        "collection_round": "full_recollection_b11",
        "campaign_revision": "b50_test",
        "execution_manifest": "configs/fake.json",
        "execution_manifest_sha256": "sha",
        "effective_until": "2026-12-31",
        "jobs": [{"job_id": "mp_sp::2023-Q1", "source": "mp_sp"}],
    }
    _backfill_backlog_identity(data)
    job = data["jobs"][0]
    assert job["collection_round"] == "full_recollection_b11"
    assert job["execution_manifest_sha256"] == "sha"


def test_merge_preserves_completed_job() -> None:
    existing = {
        "jobs": [
            {
                "job_id": "infomoney::2023-Q2",
                "execution_state": "exited",
                "coverage_state": "complete_for_defined_routes",
                "operational_disposition": "terminal_for_current_scope",
                "run_id": "wave_old",
                "source": "infomoney",
                "since": "2023-04-01",
                "until": "2023-06-30",
            }
        ]
    }
    new = {
        "collection_round": "full_recollection_b11",
        "jobs": [
            {
                "job_id": "infomoney::2023-Q2",
                "execution_state": "queued",
                "source": "infomoney",
                "since": "2023-04-01",
                "until": "2023-06-30",
                "run_id": "wave_new",
                "priority": 0,
                "collection_round": "full_recollection_b11",
            },
            {
                "job_id": "exame::2023-Q2",
                "execution_state": "queued",
                "source": "exame",
                "since": "2023-04-01",
                "until": "2023-06-30",
                "run_id": "wave_exame",
                "priority": 0,
                "collection_round": "full_recollection_b11",
            },
        ],
    }
    merged = merge_generate_jobs(existing, new)
    by_id = {j["job_id"]: j for j in merged["jobs"]}
    assert by_id["infomoney::2023-Q2"]["run_id"] == "wave_old"
    assert "exame::2023-Q2" in by_id


def test_dry_run_does_not_mutate_backlog_file(tmp_path: Path, monkeypatch) -> None:
    backlog = tmp_path / "backlog.json"
    payload = {
        "schema_version": "historical_collection_backlog_v2",
        "jobs": [
            {
                "job_id": "infomoney::2023-Q1",
                "execution_state": "queued",
                "coverage_state": "pending",
                "operational_disposition": "needs_retry",
                "attempt_history": [],
                "attempts": 0,
                "source": "infomoney",
                "config": "configs/campaigns/sabesp_expansao_2026/campaign.yaml",
                "run_id": "wave_dry_run_test",
                "since": "2023-01-01",
                "until": "2023-03-31",
                "campaign_revision": "b11_20261207",
                "sort_key": (0, 10, "infomoney"),
            }
        ],
    }
    atomic_save_backlog(backlog, payload, backup=False)
    digest_before = hashlib.sha256(backlog.read_bytes()).hexdigest()
    monkeypatch.setattr(
        "modules.scrapers.scripts.historical_collection_backlog.prepare_job_run_identity",
        lambda job: None,
    )
    monkeypatch.setattr(
        "modules.scrapers.scripts.historical_collection_backlog.backlog_supervisor_lock",
        lambda **kwargs: nullcontext({"pid": 1}),
    )
    run_jobs(backlog_path=backlog, max_jobs=1, dry_run=True, sources={"infomoney"})
    digest_after = hashlib.sha256(backlog.read_bytes()).hexdigest()
    assert digest_before == digest_after


def test_max_attempts_recovery_incomplete_needs_discovery() -> None:
    job = {
        "attempts": _MAX_ATTEMPTS_PER_JOB,
        "coverage_state": "recovery_incomplete",
        "operational_disposition": "needs_recovery",
    }
    apply_max_attempt_disposition(job)
    assert job["operational_disposition"] == "needs_discovery_diagnosis"
    assert job.get("recovery_exhausted") is True


def test_infer_systematic_zero_row_flags_source(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(
        "modules.scrapers.scripts.historical_collection_backlog._SOURCE_POLICY",
        tmp_path / "policy.json",
    )
    jobs = [
        {
            "source": "sabesp_noticias",
            "execution_state": "exited",
            "attempts": 3,
            "run_id": "r1",
            "since": "2022-04-01",
            "coverage_state": "partial_limit_reached",
        },
        {
            "source": "sabesp_noticias",
            "execution_state": "exited",
            "attempts": 2,
            "run_id": "r2",
            "since": "2022-07-01",
            "coverage_state": "partial_limit_reached",
        },
    ]
    monkeypatch.setattr(
        "modules.scrapers.scripts.historical_collection_backlog.logical_csv_record_count",
        lambda run_id, source: 0,
    )
    reasons = infer_systematic_zero_row_suspensions(jobs)
    assert "sabesp_noticias" in reasons


def test_suspended_source_skipped_in_run(tmp_path: Path, monkeypatch) -> None:
    backlog = tmp_path / "backlog.json"
    policy = tmp_path / "policy.json"
    stop = tmp_path / "stop"
    lock = tmp_path / "lock"
    monkeypatch.setattr(
        "modules.scrapers.scripts.historical_collection_backlog._SOURCE_POLICY",
        policy,
    )
    monkeypatch.setattr(
        "modules.scrapers.scripts.historical_collection_backlog._STOP_AFTER_BATCH",
        stop,
    )
    monkeypatch.setattr(
        "modules.scrapers.scripts.historical_collection_backlog._LOCK",
        lock,
    )
    policy.write_text(
        '{"schema_version":"source_collection_policy_v1","suspended":{"infomoney":{"active":true}}}',
        encoding="utf-8",
    )
    payload = {
        "schema_version": "historical_collection_backlog_v2",
        "jobs": [
            {
                "job_id": "infomoney::2023-Q1",
                "execution_state": "queued",
                "coverage_state": "pending",
                "operational_disposition": "needs_retry",
                "attempt_history": [],
                "attempts": 0,
                "source": "infomoney",
                "config": "configs/campaigns/sabesp_expansao_2026/campaign.yaml",
                "run_id": "wave_dry_run_test",
                "since": "2023-01-01",
                "until": "2023-03-31",
                "campaign_revision": "b11_20261207",
                "sort_key": (0, 10, "infomoney"),
            }
        ],
    }
    atomic_save_backlog(backlog, payload, backup=False)
    monkeypatch.setattr(
        "modules.scrapers.scripts.historical_collection_backlog.prepare_job_run_identity",
        lambda job: None,
    )
    monkeypatch.setattr(
        "modules.scrapers.scripts.historical_collection_backlog.backlog_supervisor_lock",
        lambda **kwargs: nullcontext({"pid": 1}),
    )
    run_jobs(backlog_path=backlog, max_jobs=1, dry_run=True, sources={"infomoney"})
    assert source_is_suspended("infomoney")


def test_agencia_brasil_q2_backlog_run_classified() -> None:
    """Run real B.6 — exit 0 mas sem registros."""
    r = assess_run_coverage(
        run_id="wave_b_backlog_agencia_brasil_2023q2_20261206",
        source="agencia_brasil",
        since="2023-04-01",
        until="2023-06-30",
        exit_code=0,
    )
    assert r["coverage_state"] in {
        "no_candidates_verified_under_routes",
        "no_candidates_found",
        "discovery_incomplete",
    }
    assert r["operational_disposition"] in {"needs_discovery_diagnosis", "needs_retry"}


def test_job_pass_kind_first_vs_recovery() -> None:
    assert job_pass_kind({"attempts": 0}) == "first_pass"
    assert job_pass_kind({"attempts": 2}) == "recovery"


def test_scope_verified_complete_not_runnable() -> None:
    from modules.scrapers.campaign.coverage_consolidation import SCOPE_VERIFIED_COMPLETE

    jobs = [
        {
            "job_id": "agencia_publica::2022-Q2",
            "source": "agencia_publica",
            "attempts": 1,
            "execution_state": "exited",
            "coverage_state": SCOPE_VERIFIED_COMPLETE,
            "operational_disposition": "terminal_for_current_scope",
            "sort_key": (20222, 50, "agencia_publica"),
        }
    ]
    picked = select_runnable_jobs(
        jobs, sources={"agencia_publica"}, job_ids=None, interval_label=None, pass_mode="any"
    )
    assert picked == []


def test_recover_running_job_from_matrix_evidence() -> None:
    """B.23 — supervisor abortado após collect_matrix exit 0 (G1 2023-Q1)."""
    job = {
        "execution_state": "running",
        "pid": 340759,
        "run_id": "wave_cand_full_recollection_b11_g1_economia_2023q1_20261207",
        "source": "g1_economia",
        "since": "2023-01-01",
        "until": "2023-03-31",
        "attempts": 1,
        "current_attempt_id": "g1_economia::2023-Q1::1::deadbeef",
        "attempt_history": [
            {
                "attempt_id": "g1_economia::2023-Q1::1::deadbeef",
                "phase": "running",
                "finished_at": None,
                "exit_code": None,
            }
        ],
        "cells_targeted": 3,
    }
    _recover_running_job_state(job)
    assert job["execution_state"] in {"exited", "queued"}
    assert job["pid"] is None
    assert job["attempt_history"][-1]["finished_at"] is not None
    assert job["attempt_history"][-1]["phase"] == "finished"


def test_parse_source_caps_validates_format() -> None:
    assert _parse_source_caps("valor:2,agencia_publica:1") == {
        "valor": 2,
        "agencia_publica": 1,
    }
    with pytest.raises(ValueError, match="fonte vazia"):
        _parse_source_caps(":1")
    with pytest.raises(ValueError, match="não inteiro"):
        _parse_source_caps("valor:abc")
    with pytest.raises(ValueError, match=">= 1"):
        _parse_source_caps("valor:0")
    with pytest.raises(ValueError, match="duplicada"):
        _parse_source_caps("valor:1,valor:2")


def test_balance_jobs_round_robin_across_sources() -> None:
    jobs = []
    for src, q in (
        ("g1_economia", "2025-Q4"),
        ("g1_economia", "2025-Q3"),
        ("valor", "2024-Q1"),
        ("valor", "2024-Q2"),
        ("agencia_publica", "2023-Q1"),
    ):
        jobs.append(
            {
                "job_id": f"{src}::{q}",
                "source": src,
                "attempts": 0,
                "execution_state": "queued",
                "coverage_state": "pending",
                "operational_disposition": "needs_retry",
                "sort_key": (20240, 50, src),
            }
        )
    ordered = select_runnable_jobs(
        jobs,
        sources={"g1_economia", "valor", "agencia_publica"},
        job_ids=None,
        interval_label=None,
        pass_mode="first_pass",
    )
    picked = balance_jobs_across_sources(
        ordered,
        max_jobs=3,
        source_caps={"valor": 2, "agencia_publica": 1, "g1_economia": 1},
    )
    sources = [j["source"] for j in picked]
    assert len(picked) == 3
    assert len(set(sources)) >= 2
    assert sources.count("g1_economia") == 1
    assert sources.count("valor") >= 1


def test_select_prefers_unattempted_quarter() -> None:
    jobs = [
        {
            "job_id": "g1::2022-Q2",
            "source": "g1_economia",
            "attempts": 2,
            "execution_state": "queued",
            "coverage_state": "discovery_incomplete",
            "operational_disposition": "needs_retry",
            "sort_key": (20222, 50, "g1_economia"),
        },
        {
            "job_id": "g1::2022-Q3",
            "source": "g1_economia",
            "attempts": 0,
            "execution_state": "queued",
            "coverage_state": "pending",
            "operational_disposition": "needs_retry",
            "sort_key": (20223, 50, "g1_economia"),
        },
    ]
    picked = select_runnable_jobs(
        jobs, sources={"g1_economia"}, job_ids=None, interval_label=None, pass_mode="first_pass"
    )
    assert len(picked) == 1
    assert picked[0]["job_id"] == "g1::2022-Q3"


def test_matrix_summary_exit_code_requires_matching_attempt(tmp_path: Path, monkeypatch) -> None:
    from modules.scrapers.scripts.historical_collection_backlog import _matrix_summary_exit_code

    campaign = "sabesp_expansao_2026"
    run_id = "wave_attempt_bind_test"
    scrape = tmp_path / "outputs/campaigns" / campaign / "scrape" / run_id
    scrape.mkdir(parents=True)
    (scrape / "matrix_summary.json").write_text(
        json.dumps(
            {
                "run_id": run_id,
                "collection_attempt_id": "job::1::aaa",
                "process_exit_code": 0,
                "generated_at": "2026-01-01T12:00:00+00:00",
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr("modules.scrapers.scripts.historical_collection_backlog.PROJECT_ROOT", tmp_path)
    assert _matrix_summary_exit_code(run_id, attempt_id="job::2::bbb") is None
    assert _matrix_summary_exit_code(run_id, attempt_id="job::1::aaa") == 0


def test_corrupt_policy_fail_closed(tmp_path: Path, monkeypatch) -> None:
    policy = tmp_path / "policy.json"
    policy.write_text("{not-json", encoding="utf-8")
    monkeypatch.setattr(
        "modules.scrapers.scripts.historical_collection_backlog._SOURCE_POLICY",
        policy,
    )
    with pytest.raises(SourcePolicyError):
        assert_source_policy_readable()
    assert source_is_suspended("any_source")


def test_resume_source_preserves_history(tmp_path: Path, monkeypatch) -> None:
    policy = tmp_path / "policy.json"
    monkeypatch.setattr(
        "modules.scrapers.scripts.historical_collection_backlog._SOURCE_POLICY",
        policy,
    )
    suspend_source("infomoney", reason="test")
    resume_source(
        "infomoney",
        reason="validated",
        campaign_revision="b22_test",
        validation_note="fixture",
    )
    data = json.loads(policy.read_text(encoding="utf-8"))
    assert not data["suspended"]["infomoney"]["active"]
    assert data["resume_history"]


def test_derive_stale_running_when_pid_dead(monkeypatch) -> None:
    job = {
        "execution_state": "running",
        "pid": 999999,
        "host": "localhost",
        "run_id": "wave_test",
        "job_id": "g1::2022-Q1",
    }
    monkeypatch.setattr(
        "modules.scrapers.scripts.historical_collection_backlog._hostname",
        lambda: "localhost",
    )
    monkeypatch.setattr(
        "modules.scrapers.scripts.historical_collection_backlog._pid_alive",
        lambda _pid: False,
    )
    monkeypatch.setattr(
        "modules.scrapers.scripts.historical_collection_backlog._find_collect_matrix_pid_for_job",
        lambda _job: None,
    )
    assert derive_running_job_status(job) == "stale_running"


def test_reconcile_stale_running_unlocks_supervisor_wait(tmp_path: Path, monkeypatch) -> None:
    backlog = tmp_path / "backlog.json"
    job = {
        "job_id": "test::2022-Q1",
        "source": "g1_economia",
        "execution_state": "running",
        "pid": 424242,
        "host": "localhost",
        "run_id": "wave_orphan",
        "attempts": 1,
        "attempt_history": [
            {
                "attempt_id": "a1",
                "phase": "running",
                "finished_at": None,
                "exit_code": None,
            }
        ],
        "coverage_state": "pending",
        "operational_disposition": "needs_retry",
    }
    atomic_save_backlog(
        backlog,
        {"schema_version": "historical_collection_backlog_v2", "jobs": [job]},
        backup=False,
    )
    monkeypatch.setattr(
        "modules.scrapers.scripts.historical_collection_backlog._hostname",
        lambda: "localhost",
    )
    monkeypatch.setattr(
        "modules.scrapers.scripts.historical_collection_backlog._pid_alive",
        lambda _pid: False,
    )
    monkeypatch.setattr(
        "modules.scrapers.scripts.historical_collection_backlog._find_collect_matrix_pid_for_job",
        lambda _job: None,
    )
    monkeypatch.setattr(
        "modules.scrapers.scripts.historical_collection_backlog._finalize_running_job_from_evidence",
        lambda _job: False,
    )
    monkeypatch.setattr(
        "modules.scrapers.scripts.historical_collection_backlog.backlog_supervisor_lock",
        lambda **kwargs: nullcontext({"pid": 1}),
    )
    summary = reconcile_stale_local_running(backlog)
    assert int(summary.get("reconciled") or 0) == 1
    data = json.loads(backlog.read_text(encoding="utf-8"))
    assert data["jobs"][0]["execution_state"] == "interrupted"


def test_actionable_count_matches_selector() -> None:
    jobs = [
        {
            "job_id": "g1::2022-Q2",
            "source": "g1_economia",
            "attempts": 0,
            "execution_state": "queued",
            "coverage_state": "pending",
            "operational_disposition": "needs_retry",
            "cell_states_before": ["not_executed"],
            "sort_key": (20222, 50, "g1_economia"),
        },
        {
            "job_id": "valor::2024-Q1",
            "source": "valor",
            "attempts": 1,
            "execution_state": "exited",
            "coverage_state": "discovery_incomplete",
            "operational_disposition": "needs_retry",
            "cell_states_before": ["not_executed"],
            "sort_key": (20241, 50, "valor"),
        },
    ]
    modes = ["not_executed", "recovery", "any"]
    assert count_actionable_jobs(jobs, pass_modes=modes) == len(
        {
            j["job_id"]
            for mode in modes
            for j in select_runnable_jobs(
                jobs,
                sources=None,
                job_ids=None,
                interval_label=None,
                pass_mode=mode,
            )
        }
    )