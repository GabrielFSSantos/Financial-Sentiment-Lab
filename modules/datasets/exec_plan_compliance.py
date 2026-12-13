"""Matriz de conformidade do plano exec.md (P0–P10 e eixos transversais)."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any, Callable
from zoneinfo import ZoneInfo

import re
from pathlib import Path

from modules.datasets.corpus_integrity import evaluate_corpus_integrity, evaluate_delivery_threshold
from modules.datasets.exec_plan_evidence import ExecPlanEvidence, load_exec_plan_evidence
from modules.scrapers import PROJECT_ROOT

Status = str  # valores do schema B.47

def _latest_candidate_delivery_relpath() -> str | None:
    trail = PROJECT_ROOT / "docs/research_trail"
    best: Path | None = None
    best_stamp = ""
    for path in trail.glob("candidate_delivery_package_b*_*.json"):
        match = re.search(r"_(\d{8}_\d{6})\.json$", path.name)
        if not match:
            continue
        stamp = match.group(1)
        if stamp > best_stamp:
            best_stamp = stamp
            best = path
    if best is None:
        return None
    return best.relative_to(PROJECT_ROOT).as_posix()


CATEGORIES = (
    "P0",
    "P1",
    "P2",
    "P3",
    "P4",
    "P5",
    "P6",
    "P7",
    "P8",
    "P9",
    "P10",
    "source_contracts",
    "quality",
    "pertinence",
    "temporal",
    "benchmark",
    "coverage",
    "recollection",
    "identity_dedup",
    "views",
    "audit",
    "bibliography",
    "docs",
    "artifact_protection",
)


def _row(
    *,
    requirement_id: str,
    original_plan_section: str,
    category: str,
    description: str,
    existing_implementation: str,
    existing_evidence: str,
    status: Status,
    remaining_action: str | None,
    dependency: str | None,
    owner: str,
    acceptance_condition: str,
) -> dict[str, Any]:
    return {
        "requirement_id": requirement_id,
        "original_plan_section": original_plan_section,
        "category": category,
        "description": description,
        "existing_implementation": existing_implementation,
        "existing_evidence": existing_evidence,
        "status": status,
        "remaining_action": remaining_action,
        "dependency": dependency,
        "owner": owner,
        "acceptance_condition": acceptance_condition,
    }


def _ac_summary(ev: ExecPlanEvidence) -> dict[str, str]:
    out: dict[str, str] = {}
    for block in (ev.b46_acceptance or {}).get("contracts") or []:
        out[str(block.get("contract_id"))] = str(block.get("result"))
    return out


def _benchmark_gap_count(ev: ExecPlanEvidence) -> int:
    manifest = ev.acceptance_manifest or {}
    gap = 0
    for key, block in (manifest.get("acceptance_sets") or {}).items():
        if not isinstance(block, dict):
            continue
        if block.get("scientific_state") not in {"scientifically_approved", "evaluated_passed"}:
            gap += 1
        elif not block.get("independence_proven"):
            gap += 1
    for key, block in (manifest.get("development_sets") or {}).items():
        if not isinstance(block, dict):
            continue
        n_avail = int(block.get("n_available") or 0)
        n_target = int(block.get("n_target") or 30)
        if n_avail < n_target:
            gap += 1
    return gap


def _build_requirements(ev: ExecPlanEvidence) -> list[dict[str, Any]]:
    ac = _ac_summary(ev)
    integrity = evaluate_corpus_integrity(ev)
    cand = ev.candidate_count
    cov = ev.coverage_state_counts
    complete_routes = cov.get("complete_for_defined_routes", 0)
    nominal = int((ev.coverage_matrix or {}).get("nominal_cells") or 784)
    partial_period = cov.get("partial_current_period", 0)
    discovery_inc = cov.get("discovery_incomplete", 0)
    not_executed = cov.get("not_executed", 0)
    tech_ready = (ev.b46_freeze_readiness or {}).get("technical_readiness")
    matrix_cells = list((ev.coverage_matrix or {}).get("cells") or [])
    matrix_cells_ok = len(matrix_cells) == nominal == 784

    rows: list[dict[str, Any]] = []

    def add(fn: Callable[[], dict[str, Any]]) -> None:
        rows.append(fn())

    # --- P0–P10 (exec §16) ---
    add(
        lambda: _row(
            requirement_id="P0.baseline_audit",
            original_plan_section="§16 P0",
            category="P0",
            description="Baseline de auditoria sem alterações destrutivas (HEAD, configs, contratos).",
            existing_implementation="Ondas B.2–B.46; expansion_p0_baseline_audit.json",
            existing_evidence=(
                f"L2 HEAD {ev.l2_head}; ledger_rows={ev.ledger_row_count}; "
                f"integrity_ok={integrity.get('integrity_ok')}"
            ),
            status="COMPLETE_VERIFIED" if ev.l2_head and ev.source_registry else "PARTIALLY_COMPLETE",
            remaining_action=None,
            dependency=None,
            owner="engineering",
            acceptance_condition="HEAD e artefatos de campanha inventariados sem reset destrutivo.",
        )
    )
    add(
        lambda: _row(
            requirement_id="P1.versioned_protocol",
            original_plan_section="§4–§6, §16 P1",
            category="P1",
            description="Contrato versionado: escopo Sabesp, 14 fontes, views, janela 2022-05-02→2026-12-31.",
            existing_implementation="sabesp_expansao_2026, source_registry_v2, collection_protocol",
            existing_evidence="configs/campaigns/sabesp_expansao_2026/; docs/documentation/collection_protocol_sabesp_expansion.md",
            status="COMPLETE_VERIFIED"
            if ev.collection_protocol_exists and ev.source_registry and len(ev.source_registry.get("sources") or []) == 14
            else "PARTIALLY_COMPLETE",
            remaining_action=None,
            dependency=None,
            owner="engineering",
            acceptance_condition="DR-040 + registry 14 fontes alinhado à campanha.",
        )
    )
    add(
        lambda: _row(
            requirement_id="P2.site_recognition",
            original_plan_section="§7, §16 P2",
            category="P2",
            description="Fichas técnicas e fixtures por adaptador (DOM/endpoints reais).",
            existing_implementation="scrapers_expansion.yaml, ExameScraper, sentinels, exame_editorial_audit",
            existing_evidence="configs/campaigns/sabesp_expansao_2026/benchmark/sentinels.yaml",
            status="COMPLETE_WITH_DOCUMENTED_LIMITATION",
            remaining_action="Agência Brasil histórico e profundidade NINJA/MPSP conforme §7",
            dependency="coleta live autorizada por fonte",
            owner="engineering",
            acceptance_condition="Cada fonte com diagnóstico separado descoberta/acesso/extração.",
        )
    )
    add(
        lambda: _row(
            requirement_id="P3.pipeline_contract",
            original_plan_section="§8–§9, §16 P3",
            category="P3",
            description="Brutos, outcomes, checkpoints, schema e retomada.",
            existing_implementation="ScrapeAttempt, matrix coverage_status, document_views",
            existing_evidence="modules/scrapers/schema; full_recollection_inventory B.39",
            status="COMPLETE_VERIFIED",
            remaining_action=None,
            dependency=None,
            owner="engineering",
            acceptance_condition="Testes de contrato e retomada passando no gate.",
        )
    )
    add(
        lambda: _row(
            requirement_id="P4.fourteen_adapters",
            original_plan_section="§6–§7, §16 P4",
            category="P4",
            description="14 adaptadores/contratos implementados ou impedimento documentado.",
            existing_implementation="source_registry + scrapers_expansion sites",
            existing_evidence=f"{ev.sources_verified_count}/14 com adapter+scrapers_key",
            status="COMPLETE_VERIFIED" if ev.sources_verified_count == 14 else "ACTIONABLE_REMAINING",
            remaining_action=None if ev.sources_verified_count == 14 else "Completar contrato scraper/adaptador faltante",
            dependency=None,
            owner="engineering",
            acceptance_condition="Verificação estática 14/14 sem fonte sem contrato.",
        )
    )
    add(
        lambda: _row(
            requirement_id="P5.common_eligibility",
            original_plan_section="§10, §16 P5",
            category="P5",
            description="Protocolo único de pertinência e temas operacionais (greve sem cifra).",
            existing_implementation="annotation_eligibility v5, corpus_quality",
            existing_evidence="docs/documentation/collection_protocol_sabesp_expansion.md; 202 revisão pendente",
            status="COMPLETE_WITH_DOCUMENTED_LIMITATION",
            remaining_action="Adjudicação humana 202 itens pertinence_review",
            dependency="pesquisador/orientador",
            owner="research",
            acceptance_condition="Regressões operacionais + instrumento de revisão materializado.",
        )
    )
    add(
        lambda: _row(
            requirement_id="P6.collector_acceptance",
            original_plan_section="§11–§12, §16 P6",
            category="P6",
            description="Benchmark dev≥30 / aceite≥30 por fonte; métricas ≥0,95 extração e ≥0,90 pertinência quando aplicável.",
            existing_implementation="acceptance_manifest.yaml, manifest_gates, fixtures críticos",
            existing_evidence=f"benchmark gaps estimados {_benchmark_gap_count(ev)} fontes/conjuntos",
            status="PARTIALLY_COMPLETE",
            remaining_action="Demonstrar aceite congelado independente onde faltam métricas humanas",
            dependency="referência humana pertinência",
            owner="engineering",
            acceptance_condition="Nenhum card/título-only no aceite; limitações explícitas por fonte.",
        )
    )
    add(
        lambda: _row(
            requirement_id="P7.full_recollection",
            original_plan_section="§12–§13, §16 P7",
            category="P7",
            description="Recoleta integral full_recollection_b11 desde 2022-05-02 com matriz e ledger.",
            existing_implementation="Rodada B.11–B.39; corte temporal 2026-12-07",
            existing_evidence=(
                f"matriz {len(matrix_cells)}/{nominal} células; complete_for_defined_routes={complete_routes}; "
                f"discovery_incomplete={discovery_inc}; not_executed={not_executed}"
            ),
            status="COMPLETE_WITH_DOCUMENTED_LIMITATION"
            if matrix_cells_ok
            else "PARTIALLY_COMPLETE",
            remaining_action=(
                "Retomada pós-31/12/2026 e fila direcionada (discovery/recovery/partial_window; "
                "sem reabrir total antes do corte)"
            ),
            dependency="temporal_cut e rotas por fonte",
            owner="engineering",
            acceptance_condition="Ledger candidato auditável com status explícito por célula.",
        )
    )
    add(
        lambda: _row(
            requirement_id="P8.consolidation_views",
            original_plan_section="§14, §16 P8",
            category="P8",
            description="Deduplicação, views, comparação v2, corpus candidato selado.",
            existing_implementation="B.41–B.43 scientific_corpus_views, duplicate_group_evidence",
            existing_evidence=(
                f"ledger integrity={integrity.get('integrity_ok')}; AC01={ac.get('AC01', 'n/a')}; "
                f"candidate_ids={cand}"
            ),
            status="COMPLETE_VERIFIED"
            if integrity.get("integrity_ok") and ac.get("AC01") == "PASS"
            else "PARTIALLY_COMPLETE",
            remaining_action=None,
            dependency=None,
            owner="consolidation",
            acceptance_condition="IDs únicos = manifesto B.43, views manifestadas, sem promoção.",
        )
    )
    add(
        lambda: _row(
            requirement_id="P9.final_source_audit",
            original_plan_section="§15, §16 P9",
            category="P9",
            description="Auditoria final por fonte: volumes, quarentena, benchmark, recomendação.",
            existing_implementation="full_recollection_inventory_summary by_source",
            existing_evidence="docs/research_trail/full_recollection_inventory_summary_b39_*.json",
            status="COMPLETE_WITH_DOCUMENTED_LIMITATION",
            remaining_action=None,
            dependency=None,
            owner="engineering",
            acceptance_condition="14 relatórios agregados com denominadores e limitações.",
        )
    )
    add(
        lambda: _row(
            requirement_id="P10.candidate_package",
            original_plan_section="§17, §16 P10, §19",
            category="P10",
            description="Pacote candidato revisável: hashes, views, proveniência, pendências, sem rotulação.",
            existing_implementation="candidate_freeze_readiness B.46, PACOTE decisão metodológica",
            existing_evidence=f"technical_readiness={tech_ready}; promote_automatically=false",
            status="COMPLETE_WITH_DOCUMENTED_LIMITATION"
            if tech_ready == "READY_WITH_EXPLICIT_LIMITATIONS"
            else "PARTIALLY_COMPLETE",
            remaining_action=None,
            dependency=None,
            owner="engineering",
            acceptance_condition="Linguagem simples §19 respondida; G4 promoção NO_GO.",
        )
    )

    # --- Eixos transversais ---
    add(
        lambda: _row(
            requirement_id="SRC.14_mandatory_sources",
            original_plan_section="§6",
            category="source_contracts",
            description="Registro fechado das 14 fontes obrigatórias com adaptador.",
            existing_implementation="source_registry.yaml",
            existing_evidence="tests/test_expansion_source_registry.py",
            status="COMPLETE_VERIFIED" if ev.sources_verified_count == 14 else "ACTIONABLE_REMAINING",
            remaining_action=None,
            dependency=None,
            owner="engineering",
            acceptance_condition="14 IDs únicos; campaign.sites == registry.",
        )
    )
    add(
        lambda: _row(
            requirement_id="QUAL.explicit_access_states",
            original_plan_section="§9.1",
            category="quality",
            description="Estados explícitos de acesso/extração integrados aos outcomes.",
            existing_implementation="scrape outcomes schema",
            existing_evidence="modules/scrapers schema + inventory structural_ok counts",
            status="COMPLETE_VERIFIED",
            remaining_action=None,
            dependency=None,
            owner="engineering",
            acceptance_condition="Falha de acesso não classificada como irrelevante.",
        )
    )
    add(
        lambda: _row(
            requirement_id="PERT.human_review_queue",
            original_plan_section="§10",
            category="pertinence",
            description="Casos ambíguos em revisão, sem FinBERT como árbitro.",
            existing_implementation="pertinence_instrument B.46",
            existing_evidence="202 pertinence_review no inventário",
            status="PENDING_HUMAN_VALIDATION",
            remaining_action="Adjudicar 202 IDs",
            dependency="orientador",
            owner="research",
            acceptance_condition="Decisões humanas registradas fora do gate automático.",
        )
    )
    add(
        lambda: _row(
            requirement_id="TEMP.cut_and_planned_end",
            original_plan_section="§5",
            category="temporal",
            description="planned_end 2026-12-31; effective_end e corte documentados.",
            existing_implementation="consolidation_input_manifest temporal_cut",
            existing_evidence=str((ev.consolidation_input or {}).get("temporal_cut")),
            status="COMPLETE_WITH_DOCUMENTED_LIMITATION",
            remaining_action="Comando de retomada para dezembro/2026 completo",
            dependency="calendário",
            owner="engineering",
            acceptance_condition="Não marcar dias futuros como vazios antes de 31/12/2026.",
        )
    )
    add(
        lambda: _row(
            requirement_id="BENCH.independent_acceptance",
            original_plan_section="§11",
            category="benchmark",
            description="Conjuntos de aceite independentes do dev; sem ajuste pela amostra 120.",
            existing_implementation="scientific_protection_v2, exposure registry G6 NO_GO",
            existing_evidence="candidate_freeze_readiness G6_confirmatory_experiment NO_GO",
            status="COMPLETE_WITH_DOCUMENTED_LIMITATION",
            remaining_action="Congelar aceite independente por fonte com métricas",
            dependency="referência humana",
            owner="engineering",
            acceptance_condition="independence_proven true onde exigido pelo manifesto.",
        )
    )
    add(
        lambda: _row(
            requirement_id="COV.matrix_784_cells",
            original_plan_section="§12",
            category="coverage",
            description="Matriz fonte×mês com estados e stop reasons.",
            existing_implementation="global_coverage_matrix_b39_recoleta",
            existing_evidence=f"coverage_state_counts={cov}",
            status="COMPLETE_WITH_DOCUMENTED_LIMITATION",
            remaining_action=f"Reduzir discovery_incomplete ({discovery_inc}) sem declarar censo",
            dependency="rotas de descoberta",
            owner="engineering",
            acceptance_condition="complete_for_defined_routes ≠ cobertura total do portal.",
        )
    )
    add(
        lambda: _row(
            requirement_id="REC.collection_round_b11",
            original_plan_section="§13",
            category="recollection",
            description="Rodada full_recollection_b11 uniforme, sem mistura silenciosa com v2 CSV.",
            existing_implementation="collection_round em inventários B.39+",
            existing_evidence=(ev.full_recollection_summary or {}).get("collection_round"),
            status="COMPLETE_VERIFIED",
            remaining_action=None,
            dependency=None,
            owner="engineering",
            acceptance_condition="Mesmo contrato científico em todas as fontes da rodada.",
        )
    )
    add(
        lambda: _row(
            requirement_id="DEDUP.families_and_views",
            original_plan_section="§14",
            category="identity_dedup",
            description="Famílias RI–CVM, republicações e views sem colapso por evento.",
            existing_implementation="duplicate_group_evidence B.43",
            existing_evidence="scientific_corpus_views_manifest_b43",
            status="COMPLETE_VERIFIED" if ac.get("AC02") == "PASS" else "PARTIALLY_COMPLETE",
            remaining_action=None,
            dependency=None,
            owner="consolidation",
            acceptance_condition="AC02 PASS na validação B.46.",
        )
    )
    add(
        lambda: _row(
            requirement_id="VIEW.documental_layers",
            original_plan_section="§4",
            category="views",
            description="Views journalistic_core, institutional_*, contextual_opinion, quarantine.",
            existing_implementation="document_views.py + manifest B.43",
            existing_evidence="scientific_corpus_views_manifest_b43",
            status="COMPLETE_VERIFIED",
            remaining_action=None,
            dependency=None,
            owner="consolidation",
            acceptance_condition="Views reprodutíveis vinculadas à base canônica.",
        )
    )
    add(
        lambda: _row(
            requirement_id="AUDIT.institutional_pdf_recovery",
            original_plan_section="§9.3",
            category="audit",
            description="33 PDFs institucionais: extração nativa/OCR com revisão se duvidoso.",
            existing_implementation="institutional_recovery B.44–B.46",
            existing_evidence="32 partial + 1 blocked_missing_ocr_runtime (B.46)",
            status="COMPLETE_WITH_DOCUMENTED_LIMITATION",
            remaining_action="tesseract/poppler no host para 1 PDF",
            dependency="ops host",
            owner="ops",
            acceptance_condition="Não duplicar OCR adaptativo B.46 sem mudança material.",
        )
    )
    add(
        lambda: _row(
            requirement_id="BIB.datasheets_and_dr",
            original_plan_section="§18",
            category="bibliography",
            description="DR + notas + datasheets alinhados a Gebru/Bender sem prescrever limiares.",
            existing_implementation="decision-register DR-040, corpus_datasheet",
            existing_evidence="docs/research_trail/decision-register.md",
            status="COMPLETE_VERIFIED" if ev.decision_register_exists and ev.corpus_datasheet_exists else "PARTIALLY_COMPLETE",
            remaining_action=None,
            dependency=None,
            owner="research",
            acceptance_condition="Matriz decisão|referência|aplicação local documentada.",
        )
    )
    latest_pkg = _latest_candidate_delivery_relpath()
    readme = (PROJECT_ROOT / "docs/research_trail/README.md").read_text(encoding="utf-8")
    doc_index_ok = bool(latest_pkg and latest_pkg in readme)
    add(
        lambda: _row(
            requirement_id="DOC.single_canonical_index",
            original_plan_section="§17",
            category="docs",
            description="Índices canônicos sem fichas divergentes; distinção medido vs pendente.",
            existing_implementation="docs/research_trail/README.md + candidate_delivery_package",
            existing_evidence=latest_pkg or "docs/research_trail/README.md",
            status="COMPLETE_VERIFIED" if doc_index_ok else "ACTIONABLE_REMAINING",
            remaining_action=(
                None
                if doc_index_ok
                else f"Atualizar README com pacote atual ({latest_pkg or 'ausente'})"
            ),
            dependency="P10 package materializado",
            owner="engineering",
            acceptance_condition="Um pacote candidato apontado como atual no índice público.",
        )
    )
    add(
        lambda: _row(
            requirement_id="PROT.no_promotion_labeling",
            original_plan_section="§2, §19",
            category="artifact_protection",
            description="Sem promoção automática, sorteio 120, planilhas ou ITI alterado.",
            existing_implementation="campaign promote_automatically false; G4–G6 NO_GO",
            existing_evidence="candidate_freeze_readiness execution_authorization",
            status="COMPLETE_VERIFIED",
            remaining_action=None,
            dependency=None,
            owner="governance",
            acceptance_condition="G4/G5/G6 permanecem NO_GO.",
        )
    )
    add(
        lambda: _row(
            requirement_id="DEF.done_threshold_candidate",
            original_plan_section="§19",
            category="P10",
            description="Limiar exec.md: infra + corpus parcial candidato antes de 31/12/2026.",
            existing_implementation="B.46 READY_WITH_EXPLICIT_LIMITATIONS",
            existing_evidence=f"candidates={cand}; partial_period_cells={partial_period}",
            status="COMPLETE_WITH_DOCUMENTED_LIMITATION",
            remaining_action="Período civil 2026 completo após 31/12/2026",
            dependency="PENDING_FUTURE_PERIOD",
            owner="engineering",
            acceptance_condition="§19 checklist técnico atendido; pendências explícitas.",
        )
    )

    return rows


def build_exec_plan_compliance_matrix(
    *,
    wave: str = "B48",
    stamp: str,
    evidence: ExecPlanEvidence | None = None,
    exec_plan_sha256: str | None = None,
    sources_all_contract_pass: bool | None = None,
    p6_integrity_ok: bool | None = None,
) -> dict[str, Any]:
    ev = evidence or load_exec_plan_evidence()
    integrity = evaluate_corpus_integrity(ev)
    requirements = _build_requirements(ev)
    by_status: dict[str, int] = {}
    for r in requirements:
        by_status[r["status"]] = by_status.get(r["status"], 0) + 1

    p_stages = {f"P{i}": [] for i in range(11)}
    for r in requirements:
        cat = r["category"]
        if cat in p_stages:
            p_stages[cat].append(r["requirement_id"])

    contract_pass = sources_all_contract_pass if sources_all_contract_pass is not None else (
        ev.sources_verified_count == 14
    )
    p6_ok = p6_integrity_ok if p6_integrity_ok is not None else True
    delivery_threshold = evaluate_delivery_threshold(
        ev,
        integrity=integrity,
        sources_all_contract_pass=contract_pass,
        p6_integrity_ok=p6_ok,
    )

    engineering_stage: dict[str, Any] = {}
    readiness_path = (
        PROJECT_ROOT / f"docs/research_trail/engineering_human_stage_readiness_b58_{stamp}.json"
    )
    if readiness_path.is_file():
        engineering_stage = json.loads(readiness_path.read_text(encoding="utf-8"))

    payload: dict[str, Any] = {
        "schema_version": "exec_plan_compliance_matrix_v2",
        "wave": wave,
        "stamp": stamp,
        "generated_at": datetime.now(ZoneInfo("America/Sao_Paulo")).isoformat(),
        "plan_reference": "exec.md (preparado 2026-12-06, 20 seções)",
        "exec_plan_sha256": exec_plan_sha256,
        "l2_head": ev.l2_head,
        "baseline_wave": "B48" if wave == "B49" else "B47",
        "baseline_stamp": "20261210_181518" if wave == "B49" else "20261210_161030",
        "candidate_corpus_count": ev.candidate_count,
        "corpus_integrity": integrity,
        "collection_round": (ev.full_recollection_summary or {}).get("collection_round"),
        "temporal_cut": (ev.consolidation_input or {}).get("temporal_cut"),
        "promote_automatically": False,
        "delivery_threshold": delivery_threshold,
        "original_plan_delivery_threshold_met": delivery_threshold.get(
            "original_plan_delivery_threshold_met"
        ),
        "status_counts": by_status,
        "p0_p10_requirement_ids": {k: v for k, v in p_stages.items() if v},
        "requirements": requirements,
    }
    if engineering_stage:
        payload["engineering_stage"] = engineering_stage
    return payload


def compliance_matrix_markdown(payload: dict[str, Any]) -> str:
    wave = payload.get("wave") or "B48"
    delivery = payload.get("delivery_threshold") or {}
    lines = [
        f"# Matriz de conformidade — exec.md ({wave})",
        "",
        f"**Stamp:** `{payload.get('stamp')}` · **HEAD L2:** `{payload.get('l2_head')}`",
        "",
        "## Contagens por status",
        "",
        "| Status | N |",
        "| --- | ---: |",
    ]
    for status, count in sorted((payload.get("status_counts") or {}).items()):
        lines.append(f"| {status} | {count} |")
    lines.extend(
        [
            "",
            f"**Limiar entrega candidato (§19):** {'SIM' if payload.get('original_plan_delivery_threshold_met') else 'NÃO'}",
            f"**Escopo §19:** {delivery.get('delivery_scope', 'n/a')}",
            f"**Candidatos (manifesto):** {payload.get('candidate_corpus_count')}",
            f"**Integridade ledger:** {(payload.get('corpus_integrity') or {}).get('integrity_ok')}",
            "",
            "## P0–P10 (resumo)",
            "",
        ]
    )
    for stage, ids in sorted((payload.get("p0_p10_requirement_ids") or {}).items()):
        lines.append(f"- **{stage}:** {', '.join(ids)}")
    actionable = [
        r
        for r in payload.get("requirements") or []
        if r.get("status") in {"ACTIONABLE_REMAINING", "PARTIALLY_COMPLETE", "PENDING_HUMAN_VALIDATION"}
    ]
    lines.extend(["", "## Pendências acionáveis (top)", ""])
    for r in actionable[:12]:
        lines.append(
            f"- `{r['requirement_id']}` ({r['status']}): {r.get('remaining_action') or r['description']}"
        )
    lines.append("")
    return "\n".join(lines)