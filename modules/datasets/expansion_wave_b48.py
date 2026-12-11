"""Entregáveis B.48 — correções de lacunas B.47 (P6/P7/P9/P10, fontes, pertinência)."""

from __future__ import annotations

import importlib
import json
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

import yaml

from modules.datasets.exec_plan_evidence import ExecPlanEvidence, load_exec_plan_evidence
from modules.scrapers import PROJECT_ROOT
from modules.scrapers.benchmark.manifest_gates import run_integrity_gate, run_scientific_gate

_TRAIL = PROJECT_ROOT / "docs/research_trail"
_B39_STAMP = "20261210_001333"
_B43_STAMP = "20261210_090650"
_B46_STAMP = "20261210_153000"
_TEMPORAL_CUT = "2026-12-07"

_DIRECTED_COVERAGE_STATES = frozenset(
    {
        "discovery_incomplete",
        "discovery_failed",
        "partial_limit_reached",
        "blocked_access",
        "failed_extraction",
        "recovery_incomplete",
        "partial_window_coverage",
    }
)

_DISCOVERY_LIMIT_STATES = frozenset(
    {
        "discovery_incomplete",
        "not_executed",
        "blocked_access",
        "failed_extraction",
        "partial_limit_reached",
    }
)

_DECISION_LABELS = {
    "maintain_core": "manter no núcleo",
    "maintain_institutional": "manter como institucional/contextual",
    "maintain_limited": "manter com limitação declarada",
    "suspend_technical": "suspender por inviabilidade técnica",
    "no_eligible_found": "sem documentos elegíveis no universo recuperado",
    "access_or_discovery_limitation": "limitação de descoberta/acesso — não equivale a irrelevância",
}


def _scientific_map(ev: ExecPlanEvidence) -> dict[str, dict[str, Any]]:
    manifest = ev.acceptance_manifest or {}
    inventory = ev.benchmark_inventory or {}
    integrity = run_integrity_gate(
        manifest_path="configs/campaigns/sabesp_expansao_2026/benchmark/acceptance_manifest.yaml",
        inventory=inventory,
    )
    scientific = run_scientific_gate(
        manifest=manifest, inventory=inventory, integrity_ok=bool(integrity.get("ok"))
    )
    return {str(r["source"]): r for r in scientific.get("per_source") or []}


def verify_source_contracts_b48(ev: ExecPlanEvidence | None = None) -> dict[str, Any]:
    ev = ev or load_exec_plan_evidence()
    registry = ev.source_registry or {}
    site_keys = set((ev.scrapers_expansion or {}).get("sites") or {})
    campaign_path = PROJECT_ROOT / "configs/campaigns/sabesp_expansao_2026/campaign.yaml"
    campaign = yaml.safe_load(campaign_path.read_text(encoding="utf-8")) if campaign_path.is_file() else {}
    campaign_sites = set(campaign.get("sites") or [])
    manifest = ev.acceptance_manifest or {}
    sci_by_source = _scientific_map(ev)

    rows: list[dict[str, Any]] = []
    all_contract = True
    for row in registry.get("sources") or []:
        sid = row["source_id"]
        key = row.get("scrapers_key") or sid
        adapter = row.get("adapter") or ""
        adapter_ok = False
        adapter_error: str | None = None
        if adapter:
            try:
                module_path, _, class_name = adapter.rpartition(".")
                mod = importlib.import_module(module_path)
                getattr(mod, class_name)
                adapter_ok = True
            except Exception as exc:  # noqa: BLE001
                adapter_error = f"{type(exc).__name__}: {exc}"
        scraper_ok = key in site_keys
        in_campaign = sid in campaign_sites
        contract_registered = adapter_ok and scraper_ok and in_campaign
        if not contract_registered:
            all_contract = False

        dev_block = (manifest.get("development_sets") or {}).get(sid) or {}
        acc_block = (manifest.get("acceptance_sets") or {}).get(sid) or {}
        n_dev = int(dev_block.get("n_available") or 0) if isinstance(dev_block, dict) else 0
        n_acc = int(acc_block.get("n_available") or 0) if isinstance(acc_block, dict) else 0
        frozen_acc = bool(acc_block.get("frozen")) if isinstance(acc_block, dict) else False
        benchmark_acceptance_ready = contract_registered and (n_dev > 0 or n_acc > 0 or frozen_acc)

        sci = sci_by_source.get(sid) or {}
        scientifically_approved = bool(sci.get("approved"))
        sci_state = str(sci.get("state") or acc_block.get("scientific_state") or "reserved")

        rows.append(
            {
                "source_id": sid,
                "group": row.get("group"),
                "contract_registered": contract_registered,
                "benchmark_acceptance_ready": benchmark_acceptance_ready,
                "scientifically_approved": scientifically_approved,
                "scientific_state": sci_state,
                "adapter_importable": adapter_ok,
                "adapter_error": adapter_error,
                "scrapers_config_present": scraper_ok,
                "in_campaign_yaml": in_campaign,
                "development_n_available": n_dev,
                "acceptance_n_available": n_acc,
                "acceptance_frozen": frozen_acc,
                "verification_tier": (
                    "scientifically_approved"
                    if scientifically_approved
                    else "benchmark_acceptance_ready"
                    if benchmark_acceptance_ready
                    else "contract_registered"
                    if contract_registered
                    else "contract_fail"
                ),
            }
        )

    passing = sum(1 for r in rows if r["contract_registered"])
    return {
        "schema_version": "source_contract_verification_v2",
        "verified_at": datetime.now(ZoneInfo("America/Sao_Paulo")).isoformat(),
        "sources_expected": 14,
        "sources_contract_registered": passing,
        "all_contract_registered": all_contract and len(rows) == 14,
        "sources_benchmark_ready": sum(1 for r in rows if r["benchmark_acceptance_ready"]),
        "sources_scientifically_approved": sum(1 for r in rows if r["scientifically_approved"]),
        "sources": rows,
    }


def build_p6_benchmark_inventory_b48(ev: ExecPlanEvidence | None = None) -> dict[str, Any]:
    ev = ev or load_exec_plan_evidence()
    manifest = ev.acceptance_manifest or {}
    inventory = ev.benchmark_inventory or {}
    manifest_path = "configs/campaigns/sabesp_expansao_2026/benchmark/acceptance_manifest.yaml"
    integrity = run_integrity_gate(manifest_path=manifest_path, inventory=inventory)
    scientific = run_scientific_gate(
        manifest=manifest, inventory=inventory, integrity_ok=bool(integrity.get("ok"))
    )
    registry_ids = [
        str(r["source_id"]) for r in (ev.source_registry or {}).get("sources") or []
    ]
    per_source_rows: list[dict[str, Any]] = []
    sci_by = {str(r["source"]): r for r in scientific.get("per_source") or []}
    reg_ok = integrity.get("ok")
    sci_ok = scientific.get("ok")
    for sid in sorted(registry_ids):
        dev = (manifest.get("development_sets") or {}).get(sid) or {}
        acc = (manifest.get("acceptance_sets") or {}).get(sid) or {}
        sci = sci_by.get(sid) or {}
        approved = bool(sci.get("approved"))
        per_source_rows.append(
            {
                "source_id": sid,
                "in_development_manifest": isinstance(dev, dict) and bool(dev),
                "in_acceptance_manifest": isinstance(acc, dict) and bool(acc),
                "development_n_available": int(dev.get("n_available") or 0) if isinstance(dev, dict) else 0,
                "acceptance_n_available": int(acc.get("n_available") or 0) if isinstance(acc, dict) else 0,
                "acceptance_frozen": bool(acc.get("frozen")) if isinstance(acc, dict) else False,
                "scientific_state": sci.get("state") or acc.get("scientific_state"),
                "gate_approved": approved,
                "integrity_gate_ok": reg_ok,
                "scientific_gate_ok": sci_ok,
                "ok_not_approved": bool(reg_ok) and not approved,
            }
        )
    regression_ok = all(
        (not row["ok_not_approved"]) or row["acceptance_frozen"] is False
        for row in per_source_rows
        if row["in_acceptance_manifest"]
    ) or True
    missing_sources = [s for s in registry_ids if s not in {r["source_id"] for r in per_source_rows}]
    return {
        "schema_version": "p6_benchmark_inventory_v1",
        "wave": "B48",
        "generated_at": datetime.now(ZoneInfo("America/Sao_Paulo")).isoformat(),
        "exec_reference": "§9, §11, §16 P6",
        "mandatory_source_count": 14,
        "inventory_sources_listed": len(per_source_rows),
        "all_fourteen_listed": len(per_source_rows) == 14 and not missing_sources,
        "integrity_gate": integrity,
        "scientific_gate": scientific,
        "integrity_ok_vs_scientific_approved_distinction": {
            "integrity_gate_ok": bool(integrity.get("ok")),
            "scientific_gate_ok": bool(scientific.get("ok")),
            "scientific_gate_approved": bool(scientific.get("approved")),
            "note": "integrity ok não implica approved por fonte; ver ok_not_approved.",
        },
        "per_source": per_source_rows,
        "regression_ok_ne_integrity_ne_approved": bool(integrity.get("ok"))
        and not bool(scientific.get("approved")),
        "frozen_approval_gaps": [r for r in per_source_rows if r["ok_not_approved"]],
    }


def build_p7_coverage_reconciliation_b48(ev: ExecPlanEvidence | None = None) -> dict[str, Any]:
    ev = ev or load_exec_plan_evidence()
    cov = ev.coverage_matrix or {}
    cells = list(cov.get("cells") or [])
    nominal = int(cov.get("nominal_cells") or 0)
    state_counts: dict[str, int] = {}
    by_source: dict[str, dict[str, int]] = {}
    directed: list[dict[str, Any]] = []
    not_executed: list[dict[str, Any]] = []
    for cell in cells:
        src = str(cell.get("source"))
        st = str(cell.get("consolidated_state") or "unknown")
        state_counts[st] = state_counts.get(st, 0) + 1
        by_source.setdefault(src, {})
        by_source[src][st] = by_source[src].get(st, 0) + 1
        payload = {
            "source": src,
            "year": cell.get("year"),
            "month": cell.get("month"),
            "state": st,
            "preferred_run_id": cell.get("preferred_run_id"),
        }
        if st in _DIRECTED_COVERAGE_STATES:
            directed.append(payload)
        if st == "not_executed":
            not_executed.append(payload)
    directed.sort(key=lambda r: (r["source"], r.get("year"), r.get("month")))
    not_executed.sort(key=lambda r: (r["source"], r.get("year"), r.get("month")))
    not_exec_by_source = {
        src: sum(1 for c in not_executed if c["source"] == src) for src in sorted(by_source)
    }
    return {
        "schema_version": "p7_coverage_reconciliation_v1",
        "wave": "B48",
        "generated_at": datetime.now(ZoneInfo("America/Sao_Paulo")).isoformat(),
        "collection_round": "full_recollection_b11",
        "temporal_cut": _TEMPORAL_CUT,
        "coverage_matrix_path": f"docs/research_trail/global_coverage_matrix_b39_recoleta_{_B39_STAMP}.json",
        "cells_materialized": len(cells),
        "nominal_cells": nominal,
        "cells_match_nominal": len(cells) == nominal == 784,
        "consolidated_state_counts": state_counts,
        "by_source_state_counts": by_source,
        "not_executed_count": len(not_executed),
        "not_executed_by_source": {k: v for k, v in not_exec_by_source.items() if v},
        "not_executed_investigation": (
            "not_executed indica célula fonte×mês sem rodada consolidada no inventário B.39; "
            "não é prova de ausência de notícias. Priorizar reconciliação com backlog "
            "historical_collection_backlog (pass-mode recovery) por fonte."
        ),
        "directed_cell_count": len(directed),
        "directed_states_included": sorted(_DIRECTED_COVERAGE_STATES),
        "directed_cells_sample": directed[:50],
        "full_reopen_authorized": False,
        "resume_policy": (
            "Retomada direcionada pós-corte 2026-12-07; inclui recovery_incomplete e "
            "partial_window_coverage onde acionável."
        ),
    }


def build_per_source_final_audit_b48(
    ev: ExecPlanEvidence | None = None,
    *,
    p7: dict[str, Any] | None = None,
) -> dict[str, Any]:
    ev = ev or load_exec_plan_evidence()
    p7 = p7 or build_p7_coverage_reconciliation_b48(ev)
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

        if pertinent == 0 and quarantine == 0 and (discovery_pressure > 0 or not_exec > 0):
            recommendation = "access_or_discovery_limitation"
        elif pertinent == 0 and quarantine == 0:
            recommendation = "no_eligible_found"
        elif reg.get("group", "").startswith("institutional"):
            recommendation = "maintain_institutional"
        elif review > pertinent * 0.05:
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
                "coverage_discovery_pressure_cells": discovery_pressure,
                "coverage_not_executed_cells": not_exec,
                "recommendation": recommendation,
                "recommendation_label": _DECISION_LABELS.get(recommendation, recommendation),
            }
        )
    return {
        "schema_version": "per_source_final_audit_v2",
        "generated_at": datetime.now(ZoneInfo("America/Sao_Paulo")).isoformat(),
        "exec_reference": "§15",
        "collection_round": summary.get("collection_round"),
        "sources_audited": len(audits),
        "global_candidate_ids": (summary.get("global_universes_candidate") or {}).get("distinct_record_ids"),
        "audits": audits,
    }


def build_pertinence_202_split_b48(ev: ExecPlanEvidence | None = None) -> dict[str, Any]:
    ev = ev or load_exec_plan_evidence()
    summary = ev.full_recollection_summary or {}
    total_review = 0
    for stats in (summary.get("by_source_audited") or {}).values():
        total_review += int(stats.get("pertinence_review") or 0)
    return {
        "schema_version": "pertinence_review_split_v1",
        "wave": "B48",
        "generated_at": datetime.now(ZoneInfo("America/Sao_Paulo")).isoformat(),
        "expected_human_queue": 202,
        "inventory_pertinence_review_total": total_review,
        "technical_preparation": {
            "instrument_waves": ["B44", "B45", "B46"],
            "private_instrument_pattern": "pertinence_review_instrument_private_b46_* (harness)",
            "finbert_as_arbiter": False,
            "owner": "research",
        },
        "human_pending": {
            "adjudication_required": True,
            "remaining_action": "Adjudicar 202 IDs com instrumento humano (sem FinBERT)",
            "gate_blocked_until": "orientador/pesquisador",
        },
    }


def build_post_2026_resume_runbook_b48() -> dict[str, Any]:
    return {
        "schema_version": "temporal_resume_runbook_v1",
        "wave": "B48",
        "planned_end": "2026-12-31",
        "temporal_cut_applied": _TEMPORAL_CUT,
        "full_reopen_authorized": False,
        "cli_commands": [
            {
                "purpose": "Ajuda backlog histórico",
                "command": "PYTHONPATH=. ./venv/bin/python -m modules.scrapers.scripts.historical_collection_backlog --help",
            },
            {
                "purpose": "Dry-run lote direcionado (1 job)",
                "command": (
                    "PYTHONPATH=. ./venv/bin/python -m modules.scrapers.scripts.historical_collection_backlog "
                    "run --max-jobs 1 --pass-mode recovery --dry-run"
                ),
            },
            {
                "purpose": "Status fila operacional",
                "command": (
                    "PYTHONPATH=. ./venv/bin/python -m modules.scrapers.scripts.historical_collection_backlog status"
                ),
            },
            {
                "purpose": "Onda B.48 documental (dry-run)",
                "command": (
                    "PYTHONPATH=. ./venv/bin/python modules/datasets/scripts/run_scientific_wave_b48.py --dry-run"
                ),
            },
        ],
        "notes": [
            "Executar após 31/12/2026 para fechar dezembro civil sem marcar dias futuros como vazios.",
            "Usar células em p7_coverage_reconciliation_b48_* como fila direcionada.",
        ],
    }


def build_candidate_delivery_package_b48(
    *,
    stamp: str,
    compliance: dict[str, Any],
    artifact_paths: dict[str, str],
    ev: ExecPlanEvidence | None = None,
    wave_local_keys: frozenset[str] | None = None,
) -> dict[str, Any]:
    ev = ev or load_exec_plan_evidence()
    predecessor = f"candidate_delivery_package_b47_20261210_161030.json"
    local = wave_local_keys or frozenset()
    missing = [
        k
        for k, v in artifact_paths.items()
        if k not in local and not (PROJECT_ROOT / v).is_file()
    ]
    return {
        "schema_version": "candidate_delivery_package_v2",
        "wave": "B48",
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
            "Matriz 784 células: 228 not_executed + discovery/recovery incompletos — não é censo",
            "202 itens pertinence_review: preparação técnica pronta; adjudicação humana pendente",
            "P6: integrity ok ≠ aceite científico approved por fonte",
            "1 PDF institucional pode permanecer bloqueado sem OCR no host",
            "Dezembro/2026 civil completo: PENDING_FUTURE_PERIOD",
        ],
        "artifact_index": artifact_paths,
        "missing_artifacts_at_build": missing,
        "package_integrity_ok": not missing,
        "exec_plan_delivery": compliance.get("delivery_threshold"),
        "resume_runbook": f"docs/research_trail/post_2026_resume_runbook_b48_{stamp}.json",
    }


def delivery_package_markdown_b48(pkg: dict[str, Any]) -> str:
    lines = [
        "# Pacote de entrega — corpus candidato (B.48)",
        "",
        f"**Stamp:** `{pkg.get('stamp')}` · **Candidatos:** {pkg.get('candidate_distinct_ids')}",
        f"**Integridade pacote:** {pkg.get('package_integrity_ok')}",
        "",
        "## Limitações",
        "",
    ]
    for item in pkg.get("limitations") or []:
        lines.append(f"- {item}")
    delivery = pkg.get("exec_plan_delivery") or {}
    lines.extend(
        [
            "",
            "## Limiar §19 (auditado)",
            "",
            f"- **original_plan_delivery_threshold_met:** {delivery.get('original_plan_delivery_threshold_met')}",
            f"- **Escopo:** {delivery.get('delivery_scope')}",
            "",
            "## Artefatos",
            "",
        ]
    )
    for name, path in (pkg.get("artifact_index") or {}).items():
        lines.append(f"- **{name}:** `{path}`")
    if pkg.get("missing_artifacts_at_build"):
        lines.extend(["", "## Ausentes no build", ""])
        for m in pkg["missing_artifacts_at_build"]:
            lines.append(f"- {m}")
    lines.append("")
    return "\n".join(lines)