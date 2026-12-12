from __future__ import annotations

import json
from pathlib import Path

from modules.datasets.corpus_integrity import evaluate_corpus_integrity
from modules.datasets.exec_plan_compliance import build_exec_plan_compliance_matrix
from modules.datasets.exec_plan_evidence import load_exec_plan_evidence, resolve_trail_relpath
from modules.datasets.expansion_wave_b48 import (
    build_candidate_delivery_package_b48,
    build_p6_benchmark_inventory_b48,
    build_p7_coverage_reconciliation_b48,
    verify_source_contracts_b48,
)
from modules.scrapers import PROJECT_ROOT


def test_compliance_not_hardcoded_to_5772_literal() -> None:
    ev = load_exec_plan_evidence()
    integrity = evaluate_corpus_integrity(ev)
    payload = build_exec_plan_compliance_matrix(stamp="test_b48", evidence=ev)
    assert payload["schema_version"] == "exec_plan_compliance_matrix_v2"
    assert payload["corpus_integrity"]["integrity_ok"] is True
    assert payload["candidate_corpus_count"] == integrity["expected_candidate_ids"]
    for row in payload.get("requirements") or []:
        cond = str(row.get("acceptance_condition") or "")
        assert "5772" not in cond, row.get("requirement_id")


def test_p6_integrity_ok_distinct_from_scientific_approved() -> None:
    rel = "benchmark_inventory_individual_b58_20261212_121816.json"
    if not resolve_trail_relpath(rel).is_file():
        rel = "benchmark_inventory_individual_b57_20261211_153859.json"
    if not resolve_trail_relpath(rel).is_file():
        import pytest

        pytest.skip("inventário reconciliado B58/B57 ausente neste clone")
    ev = load_exec_plan_evidence(benchmark_inventory_relpath=rel)
    p6 = build_p6_benchmark_inventory_b48(ev)
    assert p6["all_fourteen_listed"] is True
    assert (p6["integrity_gate"] or {}).get("ok") is True
    assert (p6["scientific_gate"] or {}).get("approved") is False
    assert p6["regression_ok_ne_integrity_ne_approved"] is True


def test_p7_directed_includes_recovery_and_partial_window() -> None:
    p7 = build_p7_coverage_reconciliation_b48()
    ev = load_exec_plan_evidence()
    cells = list((ev.coverage_matrix or {}).get("cells") or [])
    assert p7["cells_match_nominal"] is True
    assert p7["directed_cell_count"] == sum(
        1
        for c in cells
        if str(c.get("consolidated_state"))
        in {
            "discovery_incomplete",
            "partial_limit_reached",
            "blocked_access",
            "failed_extraction",
            "recovery_incomplete",
            "partial_window_coverage",
        }
    )
    assert "recovery_incomplete" in (p7.get("directed_states_included") or [])
    assert p7["not_executed_count"] == sum(
        1 for c in cells if str(c.get("consolidated_state")) == "not_executed"
    )


def test_fourteen_source_contract_tiers() -> None:
    report = verify_source_contracts_b48()
    assert report["sources_expected"] == 14
    assert report["all_contract_registered"] is True
    for row in report["sources"]:
        assert row["contract_registered"] is True


def test_candidate_package_referential_integrity() -> None:
    stamp = "test_b48_pkg"
    ev = load_exec_plan_evidence()
    compliance = build_exec_plan_compliance_matrix(stamp=stamp, evidence=ev)
    paths = {
        "ledger": "docs/research_trail/scientific_candidate_ledger_b43_20261210_090650.jsonl",
        "compliance_matrix": f"docs/research_trail/exec_plan_compliance_matrix_b48_{stamp}.json",
    }
    pkg = build_candidate_delivery_package_b48(
        stamp=stamp,
        compliance=compliance,
        artifact_paths=paths,
        ev=ev,
    )
    assert pkg["schema_version"] == "candidate_delivery_package_v2"
    assert "compliance_matrix" in pkg["missing_artifacts_at_build"]
    assert (PROJECT_ROOT / paths["ledger"]).is_file()