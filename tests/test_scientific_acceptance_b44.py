"""Aceitação B.44 — validadores adversariais."""

from __future__ import annotations

import json

from modules.datasets.scientific_acceptance import (
    EXPECTED_CANDIDATES,
    adversarial_fail_examples,
    validate_ac01_baseline_identity,
    validate_ac07_pertinence,
    validate_ac09_recovery,
    validate_ac10_immutability,
    _contract_summary,
)


def test_ac01_detects_duplicate_and_material_failure() -> None:
    adv = adversarial_fail_examples()[0]
    assertions = validate_ac01_baseline_identity(
        ledger_rows=adv["ledger_rows"],
        input_manifest={"snapshot_fail_closed": True, "temporal_cut": "2026-12-07"},
    )
    assert any(a["status"] == "FAIL" for a in assertions)


def test_ac09_rejects_synthetic_pending_fill() -> None:
    adv = adversarial_fail_examples()[2]
    assertions = validate_ac09_recovery(adv["recovery"])
    assert any(a["assertion_id"] == "no_synthetic_diagnostics" and a["status"] == "FAIL" for a in assertions)


def test_ac07_requires_reason_code_counts() -> None:
    pert = {"documents": [{"record_id": f"p{i}", "review_reason": "x", "pertinence_reason_code": "A"} for i in range(202)]}
    assertions = validate_ac07_pertinence(pert)
    assert any(a["assertion_id"] == "reason_code_counts_nonempty" and a["status"] == "FAIL" for a in assertions)


def test_empty_assertions_never_pass() -> None:
    summary = _contract_summary("AC99", [])
    assert summary["result"] == "FAIL"


def test_ac10_requires_hash_not_only_existence(tmp_path) -> None:
    p = tmp_path / "artifact.json"
    p.write_text('{"a":1}', encoding="utf-8")
    assertions = validate_ac10_immutability(
        benchmark_hashes={"files": {"x": {"sha256": "abc", "path": "missing.csv", "exists": False}}},
        protected_artifact_paths=[p],
        reference_hashes={p.name: "deadbeef" * 8},
    )
    hash_assertions = [a for a in assertions if "protected_hash" in a.get("assertion_id", "")]
    assert hash_assertions and hash_assertions[0]["status"] == "FAIL"


def test_adversarial_manifest_mismatch() -> None:
    adv = adversarial_fail_examples()[1]
    assertions = validate_ac01_baseline_identity(
        ledger_rows=adv["ledger_rows"],
        input_manifest=adv["input_manifest"],
    )
    assert any(a["status"] == "FAIL" for a in assertions)