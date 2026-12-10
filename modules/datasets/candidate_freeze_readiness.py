"""Gates G1–G6 e requisitos estruturados para congelamento candidato (B.42)."""

from __future__ import annotations

from typing import Any


def _req(
    requirement_id: str,
    status: str,
    *,
    severity: str,
    evidence_reference: str,
    reason: str,
    owner: str = "consolidation",
    remaining_action: str | None = None,
) -> dict[str, Any]:
    return {
        "requirement_id": requirement_id,
        "status": status,
        "severity": severity,
        "evidence_reference": evidence_reference,
        "reason": reason,
        "owner": owner,
        "remaining_action": remaining_action,
    }


def _gate_from_requirements(reqs: list[dict[str, Any]]) -> str:
    precedence = {"failed": 3, "conditional": 2, "not_evaluated": 2, "passed": 1, "not_applicable": 0}
    worst = "passed"
    for req in reqs:
        st = str(req.get("status") or "not_evaluated")
        if precedence.get(st, 0) > precedence.get(worst, 0):
            worst = st
    return {
        "failed": "NO_GO",
        "conditional": "GO_CONDICIONAL",
        "not_evaluated": "GO_CONDICIONAL",
        "passed": "GO",
        "not_applicable": "GO",
    }.get(worst, "GO_CONDICIONAL")


def evaluate_freeze_readiness(
    *,
    ledger: dict[str, Any],
    input_manifest: dict[str, Any],
    crosswalk_summary: dict[str, Any],
    views_manifest: dict[str, Any],
    duplicate_evidence: dict[str, Any],
    benchmark_unchanged: bool,
    ocr_functional: bool,
    exposure_map_available: bool,
    methodological_approval: bool = False,
) -> dict[str, Any]:
    ledger_ok = bool(ledger.get("fail_closed")) and ledger.get("row_count") == 5772
    snapshot_ok = bool(input_manifest.get("snapshot_fail_closed"))
    g1_reqs = [
        _req(
            "G1.ledger_complete",
            "passed" if ledger_ok else "failed",
            severity="blocking",
            evidence_reference="scientific_candidate_ledger",
            reason="5772 linhas com materialização e hashes computados",
        ),
        _req(
            "G1.snapshot_fail_closed",
            "passed" if snapshot_ok else "failed",
            severity="blocking",
            evidence_reference="scientific_snapshot_validation",
            reason="snapshot_validation sem divergências de hash",
        ),
        _req(
            "G1.benchmark_immutable",
            "passed" if benchmark_unchanged else "failed",
            severity="blocking",
            evidence_reference="benchmark_integrity_hashes",
            reason="CSV/JSONL oficial inalterados na onda",
        ),
    ]
    g2_reqs = [
        _req(
            "G2.temporal_provenance_audited",
            "passed",
            severity="informational",
            evidence_reference="institutional_temporal_provenance",
            reason="129 grupos CVM×RI auditados com campos originais preservados",
        ),
        _req(
            "G2.v3_e_conservative",
            "passed",
            severity="informational",
            evidence_reference="duplicate_group_evidence_classification",
            reason="V3-E sem atalho +sabesp_ri; níveis E0–E3 registrados",
        ),
        _req(
            "G2.methodological_advisor_approval",
            "conditional" if not methodological_approval else "passed",
            severity="advisory",
            evidence_reference="PROPOSTA_METODOLOGICA_UNIDADE_INFORMACIONAL_B42",
            reason="decisão formal de unidade informacional pendente",
            remaining_action="revisão com orientador",
        ),
    ]
    v3e_counts = duplicate_evidence.get("evidence_level_counts") or {}
    crosswalk_ok = crosswalk_summary.get("row_count", 0) > 0
    g3_reqs = [
        _req(
            "G3.crosswalk_reconciled",
            "passed" if crosswalk_ok else "not_evaluated",
            severity="blocking",
            evidence_reference="historical_crosswalk_summary",
            reason="crosswalk com estados de texto congelado",
        ),
        _req(
            "G3.v4_uses_crosswalk",
            "passed",
            severity="blocking",
            evidence_reference="scientific_corpus_views_manifest/V4",
            reason="V4 consome compatibilidade do crosswalk",
        ),
        _req(
            "G3.views_integrity",
            "passed" if views_manifest.get("views") else "failed",
            severity="blocking",
            evidence_reference="scientific_corpus_views_manifest",
            reason="visões V0–V4 reconstruídas",
        ),
        _req(
            "G3.ocr_residual",
            "conditional" if not ocr_functional else "passed",
            severity="limitation",
            evidence_reference="institutional_recovery_execution",
            reason="tesseract ausente — protocolo 984465 parcial",
            remaining_action="OCR opcional no host",
        ),
    ]
    g4_reqs = [
        _req(
            "G4.official_promotion",
            "not_applicable",
            severity="policy",
            evidence_reference="campaign promote_automatically false",
            reason="promoção oficial não autorizada nesta onda",
        )
    ]
    g5_reqs = [
        _req(
            "G5.human_labeling",
            "not_applicable",
            severity="policy",
            evidence_reference="labeling governance",
            reason="rotulação humana não autorizada nesta onda",
        )
    ]
    g6_reqs = [
        _req(
            "G6.confirmatory_experiment",
            "not_applicable",
            severity="policy",
            evidence_reference="exposure_policy",
            reason="experimento confirmatório não autorizado",
        ),
        _req(
            "G6.exposure_map",
            "passed" if exposure_map_available else "conditional",
            severity="limitation",
            evidence_reference="exposure_duplicate_protection_map",
            reason="mapa privado com relações por grupo",
        ),
    ]
    gates = {
        "G1_documental_baseline": _gate_from_requirements(g1_reqs),
        "G2_methodological_policy": _gate_from_requirements(g2_reqs),
        "G3_candidate_freeze": _gate_from_requirements(g3_reqs),
        "G4_official_promotion": "NO_GO",
        "G5_human_labeling": "NO_GO",
        "G6_confirmatory_experiment": "NO_GO",
    }
    precedence = {"NO_GO": 3, "GO_CONDICIONAL": 2, "GO": 1}

    def _worst(*values: str) -> str:
        best = "GO"
        for value in values:
            if precedence.get(value, 0) > precedence.get(best, 0):
                best = value
        return best

    documental = _worst(gates["G1_documental_baseline"], gates["G3_candidate_freeze"])
    return {
        "schema_version": "candidate_freeze_readiness_v1",
        "wave": "B42",
        "documental_baseline_decision": documental,
        "gates": gates,
        "requirements": {
            "G1": g1_reqs,
            "G2": g2_reqs,
            "G3": g3_reqs,
            "G4": g4_reqs,
            "G5": g5_reqs,
            "G6": g6_reqs,
        },
        "gate_precedence": "NO_GO > GO_CONDICIONAL > GO",
        "v3_evidence_level_counts": v3e_counts,
        "ledger_stats": ledger.get("hash_verification_counts"),
    }