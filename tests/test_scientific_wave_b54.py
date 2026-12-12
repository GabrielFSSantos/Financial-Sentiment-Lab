from __future__ import annotations

from pathlib import Path

import pytest

from modules.datasets.expansion_wave_b51 import build_candidate_delivery_package_b51
from modules.datasets.pdf_runtime_validation import _extract_fixture_probe, _fixture_bytes
from modules.datasets.scientific_wave_ops import classify_runner_exit, validate_delivery_semantics
from modules.scrapers import PROJECT_ROOT
from modules.scrapers.campaign.coverage_status import matrix_coverage_status
from modules.scrapers.schema.outcomes import ScrapeOutcome, ScrapeRunMeta
from modules.scrapers.scripts.historical_collection_backlog import (
    _manifest_identity_backfill_allowed,
    merge_generate_jobs,
)


def test_merge_preserves_identity_for_running_job() -> None:
    existing = {
        "collection_round": "full_recollection_b11",
        "jobs": [
            {
                "job_id": "valor::2023-Q1",
                "execution_state": "running",
                "collection_round": "legacy_round",
                "coverage_state": "pending",
            }
        ],
    }
    new = {
        "collection_round": "full_recollection_b11",
        "jobs": [{"job_id": "valor::2023-Q1", "execution_state": "queued"}],
    }
    merged = merge_generate_jobs(existing, new)
    job = merged["jobs"][0]
    assert job["collection_round"] == "legacy_round"
    assert job["execution_state"] == "running"


def test_merge_window_extension_reopens_complete_job() -> None:
    existing = {
        "jobs": [
            {
                "job_id": "sabesp_noticias::2026-Q4",
                "execution_state": "exited",
                "coverage_state": "complete_for_defined_routes",
                "until": "2026-12-07",
                "collection_round": "full_recollection_b11",
            }
        ]
    }
    new = {
        "collection_round": "full_recollection_b11",
        "jobs": [
            {
                "job_id": "sabesp_noticias::2026-Q4",
                "until": "2026-12-31",
                "execution_state": "queued",
            }
        ],
    }
    merged = merge_generate_jobs(existing, new)
    job = merged["jobs"][0]
    assert job["until"] == "2026-12-31"
    assert job["coverage_state"] == "partial_window_coverage"
    assert job["operational_disposition"] == "needs_retry"


def test_manifest_backfill_blocked_for_unverified_identity() -> None:
    job = {
        "execution_state": "exited",
        "attempts": 2,
        "run_id": "wave_historical_x",
        "identity_provenance": {"collection_round": "backfill_unverified"},
        "collection_round": "full_recollection_b11",
    }
    assert _manifest_identity_backfill_allowed(job) is False


def test_validate_delivery_historical_ledger_not_stale_false_positive() -> None:
    ledger = "docs/research_trail/scientific_candidate_ledger_b43_20261210_090650.jsonl"
    if not (PROJECT_ROOT / ledger).is_file():
        pytest.skip("ledger B43 ausente")
    semantics = validate_delivery_semantics(
        wave="B54",
        stamp="20990101_000000",
        p6={"wave": "B54", "schema_version": "p6_benchmark_inventory_v1", "integrity_gate": {"ok": True}},
        sources={"all_contract_registered": True},
        compliance={"schema_version": "exec_plan_compliance_matrix_v1"},
        artifact_paths={
            "ledger": ledger,
            "predecessor_package": "docs/research_trail/candidate_delivery_package_b53_20261211_012000.json",
        },
    )
    stale = [c for c in semantics["checks"] if c.get("id", "").startswith("artifact_wave_title_ledger")]
    assert stale == []
    hist = [c for c in semantics["checks"] if c.get("id") == "artifact_historical_ref_ledger"]
    assert hist and hist[0]["ok"] is True
    failing = {
        c["id"]
        for c in semantics["checks"]
        if c.get("ok") is False and c["id"] != "scientific_approved"
    }
    # Pacote com 2 refs: só a checagem de papéis obrigatórios (B.58) pode reprovar.
    assert failing == {"required_artifact_roles"}


def test_classify_runner_exit_technical_semantics_false_is_exit_1() -> None:
    code, reason = classify_runner_exit(
        dry_run=False,
        integrity_ok=True,
        all_contract_registered=True,
        package_integrity_ok=True,
        scientific_approved=False,
        backlog_ok=True,
        technical_semantics_ok=False,
    )
    assert code == 1
    assert reason == "technical_failure"


def test_matrix_discovery_failed_on_http_errors_exit_zero() -> None:
    status = matrix_coverage_status(
        run_meta=ScrapeRunMeta(
            site_key="agencia_brasil",
            outcome=ScrapeOutcome.FETCH_SUCCESS,
            detail="fixture",
            hits_seen=0,
            records_eligible=0,
        ),
        cell_error=None,
        playwright_skipped=False,
        discovery={
            "discovery_failed": False,
            "http_errors": [{"url": "https://example.test", "error": "timeout"}],
            "routes_exhausted": False,
        },
    )
    assert status == "discovery_failed"


def test_pdf_native_fixture_extracts_known_text() -> None:
    native_path = PROJECT_ROOT / "tests/fixtures/pdf/native_b53.pdf"
    if not native_path.is_file():
        pytest.skip("fixture ausente")
    probe = _extract_fixture_probe("native")
    assert probe["documental_text_len"] >= 3
    assert probe["text_layer_present"] is True
    mixed = _extract_fixture_probe("mixed")
    assert mixed["page_count"] == 2
    assert mixed["scanned_like_pages"] >= 1