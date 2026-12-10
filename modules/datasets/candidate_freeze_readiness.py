"""Gates G1–G6 com dependências explícitas e prontidão técnica (B.43)."""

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


def _acceptance_contract_status(acceptance_results: dict[str, Any] | None, contract_id: str) -> str:
    if not acceptance_results:
        return "not_evaluated"
    for block in acceptance_results.get("contracts") or []:
        if str(block.get("contract_id")) == contract_id:
            return str(block.get("result") or "not_evaluated")
    return "not_evaluated"


def _ac_failed_or_blocked(acceptance_results: dict[str, Any] | None, contract_ids: list[str]) -> bool:
    for cid in contract_ids:
        st = _acceptance_contract_status(acceptance_results, cid)
        if st in {"FAIL", "BLOCKED_EXTERNAL"}:
            return True
    return False


def evaluate_freeze_readiness(
    *,
    ledger: dict[str, Any],
    input_manifest: dict[str, Any],
    crosswalk_summary: dict[str, Any],
    views_manifest: dict[str, Any],
    duplicate_evidence: dict[str, Any],
    benchmark_unchanged: bool,
    ocr_functional: bool,
    exposure_registry_available: bool,
    exposure_duplicate_map_available: bool,
    exposure_validation: dict[str, Any] | None = None,
    methodological_approval: bool = False,
    acceptance_results: dict[str, Any] | None = None,
    v3e_validation_ok: bool | None = None,
    wave: str = "B43",
) -> dict[str, Any]:
    ledger_ok = bool(ledger.get("fail_closed")) and ledger.get("row_count") == 5772
    snapshot_ok = bool(input_manifest.get("snapshot_fail_closed"))
    ac_baseline_ok = not _ac_failed_or_blocked(acceptance_results, ["AC01", "AC02", "AC10"])
    ac_temporal_ok = _acceptance_contract_status(acceptance_results, "AC03") == "PASS"
    ac_v3e_ok = v3e_validation_ok if v3e_validation_ok is not None else (
        _acceptance_contract_status(acceptance_results, "AC04") == "PASS"
    )
    ac_crosswalk_ok = _acceptance_contract_status(acceptance_results, "AC05") == "PASS"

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
        _req(
            "G1.acceptance_baseline",
            "passed" if ac_baseline_ok else "failed",
            severity="blocking",
            evidence_reference="b43_acceptance_results",
            reason="AC01/AC02/AC10 sem FAIL",
        ),
    ]
    g2_reqs = [
        _req(
            "G2.temporal_coherent",
            "passed" if ac_temporal_ok else "conditional",
            severity="blocking",
            evidence_reference="scientific_corpus_views_manifest",
            reason="unit_effective_date alinhada à política da visão",
        ),
        _req(
            "G2.v3_e_evidence",
            "passed" if ac_v3e_ok else "failed",
            severity="blocking",
            evidence_reference="duplicate_group_evidence_b43",
            reason="V3-E sem atalhos E3; níveis auditáveis",
        ),
        _req(
            "G2.methodological_advisor_approval",
            "conditional" if not methodological_approval else "passed",
            severity="advisory",
            evidence_reference="PROPOSTA_METODOLOGICA_UNIDADE_INFORMACIONAL_B43",
            reason="decisão formal de unidade informacional pendente",
            remaining_action="revisão com orientador",
        ),
    ]
    v3e_counts = duplicate_evidence.get("evidence_level_counts") or {}
    views_ok = bool(views_manifest.get("views")) and all(
        (views_manifest.get("views") or {}).get(k, {}).get("unit_count") is not None
        for k in ("V0", "V1", "V2", "V3_E", "V4")
    )
    crosswalk_ok = crosswalk_summary.get("row_count", 0) > 0 and ac_crosswalk_ok

    g1_gate = _gate_from_requirements(g1_reqs)
    g2_gate = _gate_from_requirements(g2_reqs)
    g1_blocked = g1_gate == "NO_GO"
    g2_blocked = g2_gate in {"NO_GO", "GO_CONDICIONAL"}

    def _g3_status(passed: bool, blocked: bool) -> str:
        if blocked:
            return "failed"
        return "passed" if passed else "not_evaluated"

    g3_reqs = [
        _req(
            "G3.depends_on_g1",
            "failed" if g1_blocked else "passed",
            severity="blocking",
            evidence_reference="gate_dependency",
            reason="G3 bloqueado se G1 NO_GO",
        ),
        _req(
            "G3.depends_on_g2",
            "failed" if g2_gate == "NO_GO" else ("conditional" if g2_blocked else "passed"),
            severity="blocking",
            evidence_reference="gate_dependency",
            reason="G3 bloqueado se G2 NO_GO; condicional se pendente",
        ),
        _req(
            "G3.crosswalk_reconciled",
            _g3_status(crosswalk_ok, g1_blocked or g2_gate == "NO_GO"),
            severity="blocking",
            evidence_reference="historical_crosswalk_summary",
            reason="crosswalk com estados por universo",
        ),
        _req(
            "G3.v4_uses_crosswalk",
            _g3_status(ac_crosswalk_ok, g1_blocked or g2_gate == "NO_GO"),
            severity="blocking",
            evidence_reference="scientific_corpus_views_manifest/V4",
            reason="V4 consome compatibilidade do crosswalk",
        ),
        _req(
            "G3.views_integrity",
            _g3_status(views_ok, g1_blocked or g2_gate == "NO_GO"),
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
    exposure_validated = bool(
        (exposure_validation or {}).get("confirmatory_independence_ready")
    )
    exposure_fail_closed = (exposure_validation or {}).get("fail_closed", True)
    if exposure_validation is not None:
        exp_status = "passed" if exposure_validated else "failed"
        exp_reason = (
            "registro validado estritamente"
            if exposure_validated
            else "registry inválido ou incompleto — fail-closed"
        )
    else:
        exp_status = "passed" if exposure_registry_available else "conditional"
        exp_reason = "registro carregado (validação B.44 não fornecida)"

    g6_reqs = [
        _req(
            "G6.confirmatory_experiment",
            "not_applicable",
            severity="policy",
            evidence_reference="exposure_policy",
            reason="experimento confirmatório não autorizado",
        ),
        _req(
            "G6.exposure_registry",
            exp_status,
            severity="blocking" if exposure_validation is not None else "limitation",
            evidence_reference="exposure_registry",
            reason=exp_reason,
        ),
        _req(
            "G6.duplicate_relation_map",
            "passed" if exposure_duplicate_map_available else "conditional",
            severity="informational",
            evidence_reference="exposure_duplicate_protection_map",
            reason="grafo de duplicidade documental (risco indireto)",
        ),
    ]
    gates = {
        "G1_documental_baseline": g1_gate,
        "G2_methodological_policy": g2_gate,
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
    tech_limitations = []
    if not ocr_functional:
        tech_limitations.append("ocr_runtime")
    if exposure_validation is not None:
        if not exposure_validated:
            tech_limitations.append("exposure_registry_invalid")
    elif not exposure_registry_available:
        tech_limitations.append("exposure_registry_unavailable")
    if gates["G2_methodological_policy"] == "GO_CONDICIONAL":
        tech_limitations.append("advisor_methodology_pending")

    if gates["G1_documental_baseline"] == "NO_GO" or gates["G3_candidate_freeze"] == "NO_GO":
        technical_readiness = "TECHNICALLY_BLOCKED"
    elif tech_limitations:
        technical_readiness = "READY_WITH_EXPLICIT_LIMITATIONS"
    else:
        technical_readiness = "TECHNICALLY_READY"

    return {
        "schema_version": "candidate_freeze_readiness_v2",
        "wave": wave,
        "documental_baseline_decision": documental,
        "technical_readiness": technical_readiness,
        "scientific_readiness": "PENDING_ADVISOR" if not methodological_approval else "ADVISOR_APPROVED",
        "execution_authorization": {
            "official_promotion": False,
            "human_labeling": False,
            "confirmatory_experiment": False,
        },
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
        "accepted_limitations": tech_limitations,
        "limitations_semantics": {
            "identified": tech_limitations,
            "formally_accepted": [
                lim
                for lim in tech_limitations
                if lim in {"ocr_runtime"} and ocr_functional is False
            ],
            "pending_advisor_acceptance": [
                lim for lim in tech_limitations if lim not in {"ocr_runtime"}
            ],
        },
        "pending_decisions": ["methodological_unit_policy"] if not methodological_approval else [],
    }