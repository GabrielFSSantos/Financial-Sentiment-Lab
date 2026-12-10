from __future__ import annotations

from modules.datasets.exec_plan_compliance import build_exec_plan_compliance_matrix
from modules.datasets.expansion_wave_b47 import verify_source_contracts


def test_compliance_matrix_has_p0_p10_and_counts() -> None:
    payload = build_exec_plan_compliance_matrix(stamp="test_stamp")
    assert payload["schema_version"] == "exec_plan_compliance_matrix_v2"
    ids = {r["requirement_id"] for r in payload["requirements"]}
    assert "P0.baseline_audit" in ids
    assert "P10.candidate_package" in ids
    assert sum(payload["status_counts"].values()) == len(payload["requirements"])
    integrity = payload["corpus_integrity"]
    assert payload["candidate_corpus_count"] == integrity["expected_candidate_ids"]
    assert integrity["ledger_row_count_matches_expected"] is True
    assert payload["promote_automatically"] is False


def test_fourteen_source_contracts_pass() -> None:
    report = verify_source_contracts()
    assert report["sources_expected"] == 14
    assert report["sources_passing"] == 14
    assert report["all_pass"] is True