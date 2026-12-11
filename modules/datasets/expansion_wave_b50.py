"""Entregáveis B.50 — correções P6/B.49, matriz sucessora, pacote semântico."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

import yaml

from modules.datasets.exec_plan_evidence import ExecPlanEvidence, load_exec_plan_evidence
from modules.datasets.expansion_wave_b49 import (
    build_p6_benchmark_inventory_b49,
    build_p7_coverage_reconciliation_b49,
    build_per_source_final_audit_b49,
    build_pertinence_202_split_b49,
    delivery_package_markdown_b48,
    verify_source_contracts_b49,
)
from modules.datasets.scientific_wave_ops import validate_delivery_semantics
from modules.scrapers import PROJECT_ROOT

_B49_STAMP = "20261210_194700"
_TEMPORAL_MANIFEST_PRIOR = (
    "configs/campaigns/sabesp_expansao_2026/collection_execution_manifest_b12_20261207.json"
)
_TEMPORAL_MANIFEST_CURRENT = (
    "configs/campaigns/sabesp_expansao_2026/collection_execution_manifest_b50_20261210.json"
)


def _patch_wave(payload: dict[str, Any], *, wave: str = "B50", predecessor_stamp: str = _B49_STAMP) -> dict[str, Any]:
    out = dict(payload)
    out["wave"] = wave
    if "predecessor_stamp" in out or wave == "B50":
        out["predecessor_stamp"] = predecessor_stamp
    return out


def verify_source_contracts_b50(ev: ExecPlanEvidence | None = None) -> dict[str, Any]:
    return _patch_wave(verify_source_contracts_b49(ev))


def build_p6_benchmark_inventory_b50(
    ev: ExecPlanEvidence | None = None,
    *,
    inventory_relpath: str | None = None,
) -> dict[str, Any]:
    p6 = build_p6_benchmark_inventory_b49(ev, inventory_relpath=inventory_relpath)
    return _patch_wave(p6)


def build_p7_coverage_reconciliation_b50(
    ev: ExecPlanEvidence | None = None,
    *,
    coverage_matrix_relpath: str | None = None,
) -> dict[str, Any]:
    p7 = build_p7_coverage_reconciliation_b49(ev)
    p7 = _patch_wave(p7)
    p7["coverage_matrix_mode"] = "successor_reload_after_backlog"
    if coverage_matrix_relpath:
        rel = coverage_matrix_relpath.replace("\\", "/").lstrip("/")
        if rel.startswith("docs/research_trail/"):
            p7["coverage_matrix_path"] = rel
        else:
            p7["coverage_matrix_path"] = f"docs/research_trail/{rel}"
    return p7


def build_per_source_final_audit_b50(
    ev: ExecPlanEvidence | None = None,
    *,
    p7: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return _patch_wave(build_per_source_final_audit_b49(ev, p7=p7))


def build_pertinence_202_split_b50(ev: ExecPlanEvidence | None = None) -> dict[str, Any]:
    return _patch_wave(build_pertinence_202_split_b49(ev))


def build_post_2026_resume_runbook_b50(*, stamp: str) -> dict[str, Any]:
    campaign_path = PROJECT_ROOT / "configs/campaigns/sabesp_expansao_2026/campaign.yaml"
    campaign = yaml.safe_load(campaign_path.read_text(encoding="utf-8")) if campaign_path.is_file() else {}
    manifest_path = PROJECT_ROOT / _TEMPORAL_MANIFEST_CURRENT
    manifest: dict[str, Any] = {}
    if manifest_path.is_file():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    temporal = manifest.get("temporal") or {}
    return {
        "schema_version": "temporal_resume_runbook_v2",
        "wave": "B50",
        "stamp": stamp,
        "predecessor_stamp": _B49_STAMP,
        "planned_end": campaign.get("run_defaults", {}).get("planned_end") or "2026-12-31",
        "effective_until": temporal.get("effective_until") or "2026-12-31",
        "effective_until_predecessor": "2026-12-07",
        "temporal_manifest_prior": _TEMPORAL_MANIFEST_PRIOR,
        "temporal_manifest_current": _TEMPORAL_MANIFEST_CURRENT,
        "full_reopen_authorized": False,
        "cli_commands": [
            {
                "purpose": "Onda B.50 documental (sem efeitos colaterais)",
                "command": (
                    "PYTHONPATH=. ./venv/bin/python "
                    "modules/datasets/scripts/run_scientific_wave_b50.py --dry-run"
                ),
            },
            {
                "purpose": "not_executed em lotes",
                "command": (
                    "PYTHONPATH=. ./venv/bin/python -m modules.scrapers.scripts.historical_collection_backlog "
                    "run --max-jobs 3 --pass-mode not_executed --balance-sources"
                ),
            },
            {
                "purpose": "recovery após tentativas",
                "command": (
                    "PYTHONPATH=. ./venv/bin/python -m modules.scrapers.scripts.historical_collection_backlog "
                    "run --max-jobs 1 --pass-mode recovery"
                ),
            },
        ],
    }


def build_candidate_delivery_package_b50(
    *,
    stamp: str,
    compliance: dict[str, Any],
    artifact_paths: dict[str, str],
    ev: ExecPlanEvidence | None = None,
    p6: dict[str, Any] | None = None,
    sources: dict[str, Any] | None = None,
    wave_local_keys: frozenset[str] | None = None,
) -> dict[str, Any]:
    ev = ev or load_exec_plan_evidence()
    predecessor = f"candidate_delivery_package_b49_{_B49_STAMP}.json"
    local = wave_local_keys or frozenset()
    missing = [
        k
        for k, v in artifact_paths.items()
        if k not in local and not (PROJECT_ROOT / v).is_file()
    ]
    semantics = validate_delivery_semantics(
        wave="B50",
        stamp=stamp,
        p6=p6 or {},
        sources=sources or {},
        compliance=compliance,
        artifact_paths=artifact_paths,
    )
    return {
        "schema_version": "candidate_delivery_package_v2",
        "wave": "B50",
        "stamp": stamp,
        "generated_at": datetime.now(ZoneInfo("America/Sao_Paulo")).isoformat(),
        "predecessor_package": f"docs/research_trail/{predecessor}",
        "campaign_id": "sabesp_expansao_2026",
        "collection_round": "full_recollection_b11",
        "temporal_cut": "2026-12-31 civil planejado; effective_until em manifesto B50",
        "planned_end": "2026-12-31",
        "promote_automatically": False,
        "official_promotion": False,
        "candidate_distinct_ids": ev.candidate_count,
        "technical_readiness": (ev.b46_freeze_readiness or {}).get("technical_readiness"),
        "limitations": [
            "Matriz sucessora pós-backlog — não substitui histórico B39",
            "202 itens pertinence_review: adjudicação humana pendente",
            "P6: integrity ok ≠ aceite científico approved por fonte",
            "OCR host pode permanecer bloqueado sem poppler/tesseract no PATH",
        ],
        "artifact_index": artifact_paths,
        "missing_artifacts_at_build": missing,
        "package_integrity_ok": not missing,
        "package_semantic_validation": semantics,
        "package_semantics_ok": bool(semantics.get("technical_semantics_ok")) and not missing,
        "exec_plan_delivery": compliance.get("delivery_threshold"),
        "resume_runbook": f"docs/research_trail/post_2026_resume_runbook_b50_{stamp}.json",
    }


def delivery_package_markdown_b50(pkg: dict[str, Any]) -> str:
    base = delivery_package_markdown_b48(pkg)
    return base.replace("B.48", "B.50").replace("wave B48", "wave B50")