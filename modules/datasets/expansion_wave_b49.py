"""Entregáveis B.49 — execução operacional (correções B.48)."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import yaml

from modules.datasets.exec_plan_evidence import (
    ExecPlanEvidence,
    load_exec_plan_evidence,
    resolve_trail_relpath,
)
from modules.datasets.expansion_wave_b48 import (
    _DECISION_LABELS,
    _DIRECTED_COVERAGE_STATES,
    _DISCOVERY_LIMIT_STATES,
    _TEMPORAL_CUT,
    build_p6_benchmark_inventory_b48,
    build_p7_coverage_reconciliation_b48,
    build_post_2026_resume_runbook_b48,
    delivery_package_markdown_b48,
    verify_source_contracts_b48,
)
from modules.datasets.scientific_corpus_views import load_pertinence_review_from_inventory
from modules.scrapers import PROJECT_ROOT
from modules.scrapers.benchmark.manifest_gates import run_integrity_gate

_B39_STAMP = "20261210_001333"
_B48_STAMP = "20261210_181518"
_STATE_PERTINENCE = Path.home() / ".local/state/financial-sentiment-lab/pertinence"


def _load_b39_inventory() -> dict[str, Any]:
    path = PROJECT_ROOT / f"docs/research_trail/full_recollection_inventory_b39_{_B39_STAMP}.json"
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def verify_source_contracts_b49(ev: ExecPlanEvidence | None = None) -> dict[str, Any]:
    payload = verify_source_contracts_b48(ev)
    payload["wave"] = "B49"
    payload["predecessor_wave"] = "B48"
    return payload


def _reload_inventory_on_ev(
    ev: ExecPlanEvidence,
    inventory_relpath: str,
) -> None:
    path = resolve_trail_relpath(inventory_relpath)
    if not path.is_file():
        return
    payload = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(payload, dict):
        ev.benchmark_inventory = payload


def build_p6_benchmark_inventory_b49(
    ev: ExecPlanEvidence | None = None,
    *,
    inventory_relpath: str | None = None,
) -> dict[str, Any]:
    inv_rel = inventory_relpath or "benchmark_inventory_individual_20261210.json"
    if ev is None:
        ev = load_exec_plan_evidence(benchmark_inventory_relpath=inv_rel)
    elif inventory_relpath:
        _reload_inventory_on_ev(ev, inventory_relpath)
    p6 = build_p6_benchmark_inventory_b48(ev)
    manifest = ev.acceptance_manifest or {}
    inv = ev.benchmark_inventory or {}
    integrity = run_integrity_gate(
        manifest_path="configs/campaigns/sabesp_expansao_2026/benchmark/acceptance_manifest.yaml",
        inventory=inv,
    )
    dev_exame = int((manifest.get("development_sets") or {}).get("exame", {}).get("n_available") or 0)
    acc_exame = int((manifest.get("acceptance_sets") or {}).get("exame", {}).get("n_available") or 0)
    dev_cvm = int((manifest.get("development_sets") or {}).get("cvm_ipe", {}).get("n_available") or 0)
    acc_cvm = int((manifest.get("acceptance_sets") or {}).get("cvm_ipe", {}).get("n_available") or 0)
    inv_exame = int((inv.get("sources") or {}).get("exame", {}).get("acceptance_count") or 0)
    inv_cvm = int((inv.get("sources") or {}).get("cvm_ipe", {}).get("acceptance_count") or 0)
    p6.update(
        {
            "wave": "B49",
            "benchmark_reconciliation": {
                "exame_manifest_dev": dev_exame,
                "exame_manifest_acceptance": acc_exame,
                "exame_inventory_acceptance_count": inv_exame,
                "cvm_manifest_dev": dev_cvm,
                "cvm_manifest_acceptance_frozen": acc_cvm,
                "cvm_inventory_acceptance_count": inv_cvm,
                "note": (
                    "Exame: inventário pode exceder n_target (53/99) sem conflitar com painel "
                    "congelado CVM (30) — ver acceptance_manifest e independent_freeze_cvm."
                ),
            },
            "integrity_gate": integrity,
        }
    )
    return p6


def build_p7_coverage_reconciliation_b49(ev: ExecPlanEvidence | None = None) -> dict[str, Any]:
    ev = ev or load_exec_plan_evidence()
    p7 = build_p7_coverage_reconciliation_b48(ev)
    cov = ev.coverage_matrix or {}
    cells = list(cov.get("cells") or [])
    directed_full: list[dict[str, Any]] = []
    not_executed_full: list[dict[str, Any]] = []
    for cell in cells:
        src = str(cell.get("source"))
        st = str(cell.get("consolidated_state") or "unknown")
        payload = {
            "source": src,
            "year": cell.get("year"),
            "month": cell.get("month"),
            "state": st,
            "preferred_run_id": cell.get("preferred_run_id"),
        }
        if st in _DIRECTED_COVERAGE_STATES:
            directed_full.append(payload)
        if st == "not_executed":
            not_executed_full.append(payload)
    directed_full.sort(key=lambda r: (r["source"], r.get("year"), r.get("month")))
    not_executed_full.sort(key=lambda r: (r["source"], r.get("year"), r.get("month")))
    p7.update(
        {
            "wave": "B49",
            "predecessor_stamp": _B48_STAMP,
            "directed_cells_full": directed_full,
            "not_executed_cells_full": not_executed_full,
            "directed_cells_sample": directed_full[:50],
            "not_executed_investigation": (
                "Células not_executed exigem pass-mode not_executed (first_pass em lotes com "
                "cell_states_before contendo not_executed). recovery não cobre células nunca tentadas."
            ),
            "backlog_pass_mode_for_not_executed": "not_executed",
        }
    )
    return p7


def build_per_source_final_audit_b49(
    ev: ExecPlanEvidence | None = None,
    *,
    p7: dict[str, Any] | None = None,
) -> dict[str, Any]:
    ev = ev or load_exec_plan_evidence()
    p7 = p7 or build_p7_coverage_reconciliation_b49(ev)
    summary = ev.full_recollection_summary or {}
    by_src = summary.get("by_source_audited") or {}
    registry_by_id = {r["source_id"]: r for r in (ev.source_registry or {}).get("sources") or []}
    cov_by_src = p7.get("by_source_state_counts") or {}
    audits: list[dict[str, Any]] = []
    for source_id, stats in sorted(by_src.items()):
        reg = registry_by_id.get(source_id) or {}
        pertinent = int(stats.get("pertinent_sabesp") or 0)
        review = int(stats.get("pertinence_review") or 0)
        quarantine = int(stats.get("quarantine") or 0)
        src_cov = cov_by_src.get(source_id) or {}
        discovery_pressure = sum(int(src_cov.get(st) or 0) for st in _DISCOVERY_LIMIT_STATES)
        not_exec = int(src_cov.get("not_executed") or 0)
        editorial_pressure = int(stats.get("editorial_assisted_flags") or 0)

        if pertinent == 0 and quarantine == 0 and (discovery_pressure > 0 or not_exec > 0):
            recommendation = "access_or_discovery_limitation"
        elif pertinent == 0 and quarantine == 0:
            recommendation = "no_eligible_found"
        elif reg.get("group", "").startswith("institutional"):
            recommendation = "maintain_institutional"
        elif review > 0:
            recommendation = "maintain_limited"
        elif quarantine > 0:
            recommendation = "maintain_limited"
        else:
            recommendation = "maintain_core"
        audits.append(
            {
                "source_id": source_id,
                "group": reg.get("group"),
                "occurrences": stats.get("occurrences"),
                "distinct_ids": stats.get("distinct_ids"),
                "pertinent_sabesp": pertinent,
                "pertinence_review": review,
                "quarantine": quarantine,
                "editorial_assisted_flags": editorial_pressure,
                "coverage_discovery_pressure_cells": discovery_pressure,
                "coverage_not_executed_cells": not_exec,
                "recommendation": recommendation,
                "recommendation_label": _DECISION_LABELS.get(recommendation, recommendation),
                "section_15_note": "Sem limiar percentual arbitrário; fila humana>0 → maintain_limited.",
            }
        )
    return {
        "schema_version": "per_source_final_audit_v2",
        "wave": "B49",
        "generated_at": datetime.now(ZoneInfo("America/Sao_Paulo")).isoformat(),
        "exec_reference": "§15",
        "collection_round": summary.get("collection_round"),
        "sources_audited": len(audits),
        "global_candidate_ids": (summary.get("global_universes_candidate") or {}).get("distinct_record_ids"),
        "audits": audits,
    }


def _private_instrument_jsonl_paths() -> list[Path]:
    if not _STATE_PERTINENCE.is_dir():
        return []
    return sorted(_STATE_PERTINENCE.glob("pertinence_instrument_b46_*.jsonl"), reverse=True)


def build_pertinence_202_split_b49(ev: ExecPlanEvidence | None = None) -> dict[str, Any]:
    ev = ev or load_exec_plan_evidence()
    summary = ev.full_recollection_summary or {}
    total_review = 0
    for stats in (summary.get("by_source_audited") or {}).values():
        total_review += int(stats.get("pertinence_review") or 0)

    inv = _load_b39_inventory()
    rows = load_pertinence_review_from_inventory(inv) if inv else []
    ledger_ids = sorted({str(r.get("record_id")) for r in rows if r.get("record_id")})
    ledger_sha = hashlib.sha256("|".join(ledger_ids).encode()).hexdigest()

    private_ids: list[str] = []
    private_artifact: str | None = None
    for path in _private_instrument_jsonl_paths():
        private_ids = []
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            row = json.loads(line)
            doc_id = row.get("document_id")
            if doc_id:
                private_ids.append(str(doc_id))
        private_ids = sorted(set(private_ids))
        private_artifact = path.name
        break
    private_sha = hashlib.sha256("|".join(private_ids).encode()).hexdigest() if private_ids else None

    return {
        "schema_version": "pertinence_review_split_v2",
        "wave": "B49",
        "generated_at": datetime.now(ZoneInfo("America/Sao_Paulo")).isoformat(),
        "expected_human_queue": 202,
        "inventory_pertinence_review_total": total_review,
        "ledger_pertinence_review_id_count": len(ledger_ids),
        "ledger_id_set_sha256": ledger_sha,
        "private_instrument_artifact": private_artifact,
        "private_instrument_store": "local_state/financial-sentiment-lab/pertinence",
        "private_instrument_id_count": len(private_ids),
        "private_id_set_sha256": private_sha,
        "ledger_private_id_sets_equal": ledger_ids == private_ids if private_ids else None,
        "technical_preparation": {
            "instrument_waves": ["B44", "B45", "B46"],
            "finbert_as_arbiter": False,
            "owner": "research",
        },
        "human_pending": {
            "adjudication_required": True,
            "remaining_action": "Adjudicar 202 IDs com instrumento humano (sem FinBERT)",
            "gate_blocked_until": "orientador/pesquisador",
        },
    }


def build_post_2026_resume_runbook_b49() -> dict[str, Any]:
    rb = build_post_2026_resume_runbook_b48()
    campaign_path = PROJECT_ROOT / "configs/campaigns/sabesp_expansao_2026/campaign.yaml"
    campaign = yaml.safe_load(campaign_path.read_text(encoding="utf-8")) if campaign_path.is_file() else {}
    rb.update(
        {
            "wave": "B49",
            "predecessor_stamp": _B48_STAMP,
            "effective_until": campaign.get("effective_until") or campaign.get("until"),
            "planned_end": campaign.get("planned_end") or "2026-12-31",
            "temporal_cut_applied": _TEMPORAL_CUT,
        }
    )
    rb["cli_commands"] = [
        {
            "purpose": "Ajuda backlog histórico",
            "command": (
                "PYTHONPATH=. ./venv/bin/python -m modules.scrapers.scripts.historical_collection_backlog --help"
            ),
        },
        {
            "purpose": "Investigar not_executed (first_pass nos lotes corretos)",
            "command": (
                "PYTHONPATH=. ./venv/bin/python -m modules.scrapers.scripts.historical_collection_backlog "
                "run --max-jobs 2 --pass-mode not_executed --balance-sources"
            ),
        },
        {
            "purpose": "Recovery em períodos já tentados",
            "command": (
                "PYTHONPATH=. ./venv/bin/python -m modules.scrapers.scripts.historical_collection_backlog "
                "run --max-jobs 1 --pass-mode recovery"
            ),
        },
        {
            "purpose": "Reconciliar fila × artefatos",
            "command": (
                "PYTHONPATH=. ./venv/bin/python -m modules.scrapers.scripts.historical_collection_backlog reconcile"
            ),
        },
        {
            "purpose": "Onda B.49 documental",
            "command": "PYTHONPATH=. ./venv/bin/python modules/datasets/scripts/run_scientific_wave_b49.py --dry-run",
        },
    ]
    return rb


def build_candidate_delivery_package_b49(
    *,
    stamp: str,
    compliance: dict[str, Any],
    artifact_paths: dict[str, str],
    ev: ExecPlanEvidence | None = None,
) -> dict[str, Any]:
    ev = ev or load_exec_plan_evidence()
    predecessor = f"candidate_delivery_package_b48_{_B48_STAMP}.json"
    missing = [k for k, v in artifact_paths.items() if not (PROJECT_ROOT / v).is_file()]
    return {
        "schema_version": "candidate_delivery_package_v2",
        "wave": "B49",
        "stamp": stamp,
        "generated_at": datetime.now(ZoneInfo("America/Sao_Paulo")).isoformat(),
        "predecessor_package": f"docs/research_trail/{predecessor}",
        "campaign_id": "sabesp_expansao_2026",
        "collection_round": "full_recollection_b11",
        "temporal_cut": _TEMPORAL_CUT,
        "planned_end": "2026-12-31",
        "promote_automatically": False,
        "official_promotion": False,
        "candidate_distinct_ids": ev.candidate_count,
        "technical_readiness": (ev.b46_freeze_readiness or {}).get("technical_readiness"),
        "limitations": [
            "Matriz 784 células: not_executed requer pass-mode dedicado; recovery não substitui first_pass",
            "202 itens pertinence_review: adjudicação humana pendente",
            "P6: integrity ok ≠ aceite científico approved por fonte",
            "OCR host pode permanecer bloqueado sem poppler/tesseract no PATH",
            "Dezembro/2026 civil completo: PENDING_FUTURE_PERIOD",
        ],
        "artifact_index": artifact_paths,
        "missing_artifacts_at_build": missing,
        "package_integrity_ok": not missing,
        "exec_plan_delivery": compliance.get("delivery_threshold"),
        "resume_runbook": f"docs/research_trail/post_2026_resume_runbook_b49_{stamp}.json",
    }


delivery_package_markdown_b49 = delivery_package_markdown_b48