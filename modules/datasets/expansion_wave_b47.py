"""Entregáveis acionáveis B.47 — verificação fontes, P6, P7 direcionado, P9, P10."""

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

_DECISION_LABELS = {
    "maintain_core": "manter no núcleo",
    "maintain_institutional": "manter como institucional/contextual",
    "maintain_limited": "manter com limitação declarada",
    "suspend_technical": "suspender por inviabilidade técnica",
    "no_eligible_found": "sem documentos elegíveis no universo recuperado",
}


def verify_source_contracts(ev: ExecPlanEvidence | None = None) -> dict[str, Any]:
    ev = ev or load_exec_plan_evidence()
    registry = ev.source_registry or {}
    site_keys = set((ev.scrapers_expansion or {}).get("sites") or {})
    campaign_path = PROJECT_ROOT / "configs/campaigns/sabesp_expansao_2026/campaign.yaml"
    campaign = yaml.safe_load(campaign_path.read_text(encoding="utf-8")) if campaign_path.is_file() else {}
    campaign_sites = set(campaign.get("sites") or [])

    rows: list[dict[str, Any]] = []
    all_ok = True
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
            except Exception as exc:  # noqa: BLE001 — evidência de contrato
                adapter_error = f"{type(exc).__name__}: {exc}"
                all_ok = False
        scraper_ok = key in site_keys
        in_campaign = sid in campaign_sites
        ok = adapter_ok and scraper_ok and in_campaign
        if not ok:
            all_ok = False
        rows.append(
            {
                "source_id": sid,
                "group": row.get("group"),
                "registry_status": row.get("status"),
                "scrapers_key": key,
                "adapter": adapter,
                "adapter_importable": adapter_ok,
                "adapter_error": adapter_error,
                "scrapers_config_present": scraper_ok,
                "in_campaign_yaml": in_campaign,
                "discovery_routes": row.get("discovery_routes"),
                "sentinel_urls": row.get("sentinel_urls"),
                "verification": "PASS" if ok else "FAIL",
            }
        )
    return {
        "schema_version": "source_contract_verification_v1",
        "verified_at": datetime.now(ZoneInfo("America/Sao_Paulo")).isoformat(),
        "sources_expected": 14,
        "sources_passing": sum(1 for r in rows if r["verification"] == "PASS"),
        "all_pass": all_ok and len(rows) == 14,
        "sources": rows,
    }


def build_p6_acceptance_demonstration(ev: ExecPlanEvidence | None = None) -> dict[str, Any]:
    ev = ev or load_exec_plan_evidence()
    manifest = ev.acceptance_manifest or {}
    inventory = ev.benchmark_inventory or {}
    manifest_path = "configs/campaigns/sabesp_expansao_2026/benchmark/acceptance_manifest.yaml"
    integrity = run_integrity_gate(manifest_path=manifest_path, inventory=inventory)
    scientific = run_scientific_gate(manifest=manifest, inventory=inventory, integrity_ok=bool(integrity.get("ok")))
    gaps: list[dict[str, Any]] = []
    for site in scientific.get("per_source") or []:
        if not site.get("approved"):
            gaps.append(site)
    dev_shortfall = []
    for key, block in (manifest.get("development_sets") or {}).items():
        if not isinstance(block, dict):
            continue
        n_avail = int(block.get("n_available") or 0)
        n_target = int(block.get("n_target") or 30)
        if n_avail < n_target:
            dev_shortfall.append(
                {"source": key, "n_available": n_avail, "n_target": n_target, "status": block.get("status")}
            )
    return {
        "schema_version": "p6_acceptance_demonstration_v1",
        "generated_at": datetime.now(ZoneInfo("America/Sao_Paulo")).isoformat(),
        "exec_reference": "§11–§12, §16 P6",
        "integrity_gate": integrity,
        "scientific_gate": scientific,
        "development_shortfalls": dev_shortfall,
        "acceptance_gaps": gaps,
        "metrics_thresholds": manifest.get("metrics"),
        "demonstration_complete": bool(integrity.get("ok")) and not gaps,
        "note": "Métricas humanas de pertinência/extração permanecem pendentes onde scientific_state != scientifically_approved.",
    }


def build_p7_directed_recollection_audit(ev: ExecPlanEvidence | None = None) -> dict[str, Any]:
    ev = ev or load_exec_plan_evidence()
    cov_path = _TRAIL / f"global_coverage_matrix_b39_recoleta_{_B39_STAMP}.json"
    cov = ev.coverage_matrix or {}
    by_source: dict[str, dict[str, int]] = {}
    directed: list[dict[str, Any]] = []
    for cell in cov.get("cells") or []:
        src = str(cell.get("source"))
        st = str(cell.get("consolidated_state") or "unknown")
        by_source.setdefault(src, {})
        by_source[src][st] = by_source[src].get(st, 0) + 1
        if st in {"discovery_incomplete", "partial_limit_reached", "blocked_access", "failed_extraction"}:
            directed.append(
                {
                    "source": src,
                    "year": cell.get("year"),
                    "month": cell.get("month"),
                    "state": st,
                    "preferred_run_id": cell.get("preferred_run_id"),
                }
            )
    directed.sort(key=lambda r: (r["source"], r.get("year"), r.get("month")))
    return {
        "schema_version": "p7_directed_recollection_audit_v1",
        "generated_at": datetime.now(ZoneInfo("America/Sao_Paulo")).isoformat(),
        "collection_round": "full_recollection_b11",
        "temporal_cut": _TEMPORAL_CUT,
        "full_reopen_authorized": False,
        "coverage_matrix_path": cov_path.relative_to(PROJECT_ROOT).as_posix() if cov_path.is_file() else None,
        "nominal_cells": cov.get("nominal_cells"),
        "by_source_state_counts": by_source,
        "directed_cell_count": len(directed),
        "directed_cells_sample": directed[:40],
        "resume_policy": "Retomada por célula/fonte após 2026-12-07 sem invalidar ledger B.43; dezembro/2026 civil pendente.",
    }


def build_per_source_final_audit(ev: ExecPlanEvidence | None = None) -> dict[str, Any]:
    ev = ev or load_exec_plan_evidence()
    summary = ev.full_recollection_summary or {}
    by_src = summary.get("by_source_audited") or {}
    registry_by_id = {r["source_id"]: r for r in (ev.source_registry or {}).get("sources") or []}
    audits: list[dict[str, Any]] = []
    for source_id, stats in sorted(by_src.items()):
        reg = registry_by_id.get(source_id) or {}
        pertinent = int(stats.get("pertinent_sabesp") or 0)
        review = int(stats.get("pertinence_review") or 0)
        quarantine = int(stats.get("quarantine") or 0)
        if pertinent == 0 and quarantine == 0:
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
                "registry_status": reg.get("status"),
                "occurrences": stats.get("occurrences"),
                "distinct_ids": stats.get("distinct_ids"),
                "pertinent_sabesp": pertinent,
                "pertinence_review": review,
                "quarantine": quarantine,
                "jobs_audited": stats.get("jobs_audited"),
                "recommendation": recommendation,
                "recommendation_label": _DECISION_LABELS.get(recommendation, recommendation),
            }
        )
    return {
        "schema_version": "per_source_final_audit_v1",
        "generated_at": datetime.now(ZoneInfo("America/Sao_Paulo")).isoformat(),
        "exec_reference": "§15",
        "collection_round": summary.get("collection_round"),
        "sources_audited": len(audits),
        "global_candidate_ids": (summary.get("global_universes_candidate") or {}).get("distinct_record_ids"),
        "audits": audits,
    }


def build_candidate_delivery_package(
    *,
    stamp: str,
    compliance: dict[str, Any],
    ev: ExecPlanEvidence | None = None,
) -> dict[str, Any]:
    ev = ev or load_exec_plan_evidence()
    artifacts = {
        "ledger": f"docs/research_trail/scientific_candidate_ledger_b43_{_B43_STAMP}.jsonl",
        "consolidation_input": f"docs/research_trail/scientific_consolidation_input_manifest_b43_{_B43_STAMP}.json",
        "views_manifest": f"docs/research_trail/scientific_corpus_views_manifest_b43_{_B43_STAMP}.json",
        "duplicate_families": f"docs/research_trail/duplicate_group_evidence_b43_{_B43_STAMP}.json",
        "inventory_summary": f"docs/research_trail/full_recollection_inventory_summary_b39_{_B39_STAMP}.json",
        "coverage_matrix": f"docs/research_trail/global_coverage_matrix_b39_recoleta_{_B39_STAMP}.json",
        "acceptance_b46": f"docs/research_trail/b46_acceptance_results_{_B46_STAMP}.json",
        "freeze_readiness_b46": f"docs/research_trail/candidate_freeze_readiness_{_B46_STAMP}.json",
        "compliance_matrix": f"docs/research_trail/exec_plan_compliance_matrix_b47_{stamp}.json",
        "per_source_audit": f"docs/research_trail/per_source_final_audit_b47_{stamp}.json",
    }
    missing = [k for k, v in artifacts.items() if not (PROJECT_ROOT / v).is_file()]
    return {
        "schema_version": "candidate_delivery_package_v1",
        "wave": "B47",
        "stamp": stamp,
        "generated_at": datetime.now(ZoneInfo("America/Sao_Paulo")).isoformat(),
        "campaign_id": "sabesp_expansao_2026",
        "collection_round": "full_recollection_b11",
        "temporal_cut": _TEMPORAL_CUT,
        "planned_end": "2026-12-31",
        "promote_automatically": False,
        "official_promotion": False,
        "candidate_distinct_ids": ev.candidate_count,
        "technical_readiness": (ev.b46_freeze_readiness or {}).get("technical_readiness"),
        "limitations": [
            "Matriz com células discovery_incomplete — não é censo de ausência",
            "202 itens em pertinence_review aguardando humano",
            "1 PDF institucional bloqueado por OCR runtime ausente no host",
            "Dezembro/2026 civil completo pendente de PENDING_FUTURE_PERIOD",
            "Benchmark humano P6 incompleto em várias fontes",
        ],
        "artifact_index": artifacts,
        "missing_artifacts_at_build": missing,
        "exec_plan_delivery_threshold_met": compliance.get("original_plan_delivery_threshold_met"),
        "resume_command_hint": "collect_matrix / run_collection sabesp_expansao_2026 — retomada documentada em p7_directed_recollection_audit",
    }


def delivery_package_markdown(pkg: dict[str, Any]) -> str:
    lines = [
        "# Pacote de entrega — corpus candidato (B.47)",
        "",
        f"**Stamp:** `{pkg.get('stamp')}` · **Candidatos:** {pkg.get('candidate_distinct_ids')}",
        f"**Promoção oficial:** {pkg.get('official_promotion')} · **Limiar §19:** {pkg.get('exec_plan_delivery_threshold_met')}",
        "",
        "## Limitações",
        "",
    ]
    for item in pkg.get("limitations") or []:
        lines.append(f"- {item}")
    lines.extend(["", "## Artefatos", ""])
    for name, path in (pkg.get("artifact_index") or {}).items():
        lines.append(f"- **{name}:** `{path}`")
    if pkg.get("missing_artifacts_at_build"):
        lines.extend(["", "## Ausentes no build", ""])
        for m in pkg["missing_artifacts_at_build"]:
            lines.append(f"- {m}")
    lines.append("")
    return "\n".join(lines)