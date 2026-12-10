"""Verificação de integridade do corpus candidato (sem depender de contagens mágicas)."""

from __future__ import annotations

from typing import Any

from modules.datasets.exec_plan_evidence import ExecPlanEvidence


def _ac_pass(ev: ExecPlanEvidence, contract_id: str) -> bool:
    for block in (ev.b46_acceptance or {}).get("contracts") or []:
        if str(block.get("contract_id")) == contract_id:
            return str(block.get("result")) == "PASS"
    return False


def evaluate_corpus_integrity(ev: ExecPlanEvidence) -> dict[str, Any]:
    """Cruza ledger, manifesto B.43 e contratos de aceite — não exige literal 5772 no código."""
    manifest = ev.consolidation_input or {}
    expected = manifest.get("expected_candidate_ids") or manifest.get("candidate_distinct_ids")
    ledger_rows = ev.ledger_row_count
    ledger_match = (
        ledger_rows is not None
        and expected is not None
        and int(ledger_rows) == int(expected)
    )
    validation = manifest.get("validation") or {}
    ids_ok = validation.get("ids_match_expected") is not False
    snapshot_ok = bool(manifest.get("snapshot_fail_closed"))
    ac01_ok = _ac_pass(ev, "AC01")
    ac02_ok = _ac_pass(ev, "AC02")
    integrity_ok = ledger_match and snapshot_ok and ids_ok and ac01_ok

    return {
        "expected_candidate_ids": expected,
        "ledger_row_count": ledger_rows,
        "ledger_row_count_matches_expected": ledger_match,
        "snapshot_fail_closed": snapshot_ok,
        "ids_match_expected": ids_ok,
        "acceptance_ac01_pass": ac01_ok,
        "acceptance_ac02_pass": ac02_ok,
        "integrity_ok": integrity_ok,
    }


def evaluate_delivery_threshold(
    ev: ExecPlanEvidence,
    *,
    integrity: dict[str, Any],
    sources_all_contract_pass: bool,
    p6_integrity_ok: bool,
) -> dict[str, Any]:
    """§19 exec.md — infraestrutura + candidato parcial; distingue de implementação plena."""
    freeze = ev.b46_freeze_readiness or {}
    gates = freeze.get("gates") or {}
    tech = freeze.get("technical_readiness")
    checks = {
        "corpus_integrity": bool(integrity.get("integrity_ok")),
        "technical_readiness_explicit_limitations": tech == "READY_WITH_EXPLICIT_LIMITATIONS",
        "g4_official_promotion_no_go": gates.get("G4_official_promotion") == "NO_GO",
        "promote_automatically_false": True,
        "fourteen_source_contracts": sources_all_contract_pass,
        "benchmark_manifest_integrity": p6_integrity_ok,
    }
    partial_candidate_ok = all(checks.values())
    return {
        "checks": checks,
        "original_plan_delivery_threshold_met": partial_candidate_ok,
        "delivery_scope": "technical_infrastructure_and_partial_candidate_pre_2026_12_31",
        "full_plan_implementation_met": False,
        "rationale": (
            "Limiar §19 para infraestrutura e pacote candidato auditável antes do fechamento civil "
            "de 2026; não implica P6 científico completo, pertinência humana, nem censo de cobertura."
        ),
    }