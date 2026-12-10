from __future__ import annotations

from modules.datasets.expansion_wave_b49 import (
    build_candidate_delivery_package_b49,
    build_p7_coverage_reconciliation_b49,
    build_pertinence_202_split_b49,
)
from modules.datasets.exec_plan_compliance import build_exec_plan_compliance_matrix
from modules.datasets.exec_plan_evidence import load_exec_plan_evidence
from modules.scrapers import PROJECT_ROOT
from modules.scrapers.scripts.historical_collection_backlog import (
    job_pass_kind,
    job_targets_not_executed,
)


def test_p7_invariants_not_magic_counts() -> None:
    p7 = build_p7_coverage_reconciliation_b49()
    assert p7["cells_match_nominal"] is True
    assert len(p7.get("not_executed_cells_full") or []) == int(p7.get("not_executed_count") or 0)
    directed_full = p7.get("directed_cells_full") or []
    assert len(directed_full) == int(p7.get("directed_cell_count") or 0)
    assert int(p7.get("not_executed_count") or 0) + sum(
        1
        for c in (load_exec_plan_evidence().coverage_matrix or {}).get("cells") or []
        if str(c.get("consolidated_state")) != "not_executed"
    ) == 784


def test_pass_mode_not_executed_selects_first_pass_only() -> None:
    job = {
        "attempts": 0,
        "cell_states_before": ["not_executed", "discovery_incomplete"],
        "execution_state": "queued",
        "coverage_state": "pending",
        "operational_disposition": "needs_retry",
    }
    assert job_pass_kind(job) == "first_pass"
    assert job_targets_not_executed(job) is True
    job2 = {**job, "attempts": 2}
    assert job_pass_kind(job2) == "recovery"


def test_package_integrity_requires_files_on_disk() -> None:
    ev = load_exec_plan_evidence()
    compliance = build_exec_plan_compliance_matrix(wave="B49", stamp="test_b49_pkg", evidence=ev)
    paths = {
        "ledger": "docs/research_trail/scientific_candidate_ledger_b43_20261210_090650.jsonl",
        "compliance_matrix": "docs/research_trail/exec_plan_compliance_matrix_b49_test_b49_pkg.json",
    }
    pkg = build_candidate_delivery_package_b49(
        stamp="test_b49_pkg",
        compliance=compliance,
        artifact_paths=paths,
        ev=ev,
    )
    assert "compliance_matrix" in pkg["missing_artifacts_at_build"]
    assert (PROJECT_ROOT / paths["ledger"]).is_file()


def test_pertinence_split_reports_id_equality_fields() -> None:
    split = build_pertinence_202_split_b49()
    assert split["schema_version"] == "pertinence_review_split_v2"
    assert split["ledger_pertinence_review_id_count"] >= 1
    assert "ledger_id_set_sha256" in split