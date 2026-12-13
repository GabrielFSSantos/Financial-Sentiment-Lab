"""Entregáveis B.51 — manifesto explícito, matriz com collection_round, P6/P7 corrigidos."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

import yaml

from modules.datasets.exec_plan_evidence import ExecPlanEvidence, load_exec_plan_evidence
from modules.datasets.expansion_wave_b50 import (
    _TEMPORAL_MANIFEST_CURRENT,
    _TEMPORAL_MANIFEST_PRIOR,
    build_candidate_delivery_package_b50,
    build_per_source_final_audit_b50,
    build_pertinence_202_split_b50,
    delivery_package_markdown_b50,
    verify_source_contracts_b50,
)
from modules.datasets.expansion_wave_b49 import build_p7_coverage_reconciliation_b49
from modules.datasets.scientific_wave_ops import validate_delivery_semantics
from modules.scrapers import PROJECT_ROOT
from modules.scrapers.campaign.collection_execution_manifest import (
    manifest_collection_round,
    manifest_temporal_summary,
    resolve_execution_manifest_path,
)
from modules.datasets.expansion_wave_b50 import build_p6_benchmark_inventory_b50 as _p6_b50

_B50_STAMP = "20261210_210500"


_B51_STAMP_PARTIAL = "20261210_223000"

_KNOWN_PREDECESSOR_WAVE_BY_STAMP = {
    "20261211_153859": "b57",
    "20261211_143859": "b56",
    "20261211_031519": "b55",
    "20261211_012000": "b53",
    "20261210_233000": "b52",
    "20261210_223000": "b51",
    "20261210_210500": "b50",
}


def _predecessor_package_wave(stamp: str) -> str:
    known = _KNOWN_PREDECESSOR_WAVE_BY_STAMP.get(stamp)
    if known:
        return known
    found = sorted(
        (PROJECT_ROOT / "docs/research_trail").glob(f"candidate_delivery_package_b*_{stamp}.json")
    )
    if len(found) == 1:
        return found[0].name.split("_")[3]
    return "b50"


def _patch_wave(
    payload: dict[str, Any],
    *,
    wave: str = "B51",
    predecessor_stamp: str = _B50_STAMP,
) -> dict[str, Any]:
    out = dict(payload)
    out["wave"] = wave
    out["predecessor_stamp"] = predecessor_stamp
    return out


def verify_source_contracts_b51(
    ev: ExecPlanEvidence | None = None,
    *,
    wave: str = "B51",
    predecessor_stamp: str = _B50_STAMP,
) -> dict[str, Any]:
    return _patch_wave(verify_source_contracts_b50(ev), wave=wave, predecessor_stamp=predecessor_stamp)


def build_p6_benchmark_inventory_b51(
    ev: ExecPlanEvidence | None = None,
    *,
    inventory_relpath: str | None = None,
    wave: str = "B51",
    predecessor_stamp: str = _B50_STAMP,
) -> dict[str, Any]:
    p6 = _patch_wave(
        _p6_b50(ev, inventory_relpath=inventory_relpath),
        wave=wave,
        predecessor_stamp=predecessor_stamp,
    )
    integrity = p6.get("integrity_gate") or {}
    recounted = integrity.get("recounted") or {}
    acc_by = recounted.get("acceptance_by_source") or {}
    dev_by = recounted.get("development_by_source") or {}
    manifest = (ev or load_exec_plan_evidence(benchmark_inventory_relpath=inventory_relpath)).acceptance_manifest or {}
    br = dict(p6.get("benchmark_reconciliation") or {})
    br.update(
        {
            "exame_inventory_acceptance_count": int(acc_by.get("exame") or 0),
            "exame_inventory_development_count": int(dev_by.get("exame") or 0),
            "cvm_inventory_acceptance_count": int(acc_by.get("cvm_ipe") or 0),
            "exame_manifest_acceptance": int((manifest.get("acceptance_sets") or {}).get("exame", {}).get("n_available") or 0),
            "reconciliation_source": "integrity_gate.recounted",
        }
    )
    p6["benchmark_reconciliation"] = br
    p6["integrity_gate"] = integrity
    return p6


def build_p7_coverage_reconciliation_b51(
    ev: ExecPlanEvidence | None = None,
    *,
    coverage_matrix_relpath: str | None = None,
    wave: str = "B51",
    predecessor_stamp: str = _B50_STAMP,
) -> dict[str, Any]:
    ev = ev or load_exec_plan_evidence(coverage_matrix_relpath=coverage_matrix_relpath)
    p7 = build_p7_coverage_reconciliation_b49(ev)
    p7 = _patch_wave(p7, wave=wave, predecessor_stamp=predecessor_stamp)
    temporal = manifest_temporal_summary()
    p7["coverage_matrix_mode"] = "successor_collection_round_filtered"
    p7["planned_end"] = temporal["planned_end"]
    p7["effective_until"] = temporal["effective_until"]
    p7["observed_until"] = temporal["observed_until"]
    p7["candidate_temporal_cut"] = temporal["candidate_temporal_cut"]
    p7["temporal_cut"] = temporal["observed_until"]
    p7["execution_manifest"] = temporal["manifest_path"]
    if coverage_matrix_relpath:
        rel = coverage_matrix_relpath.replace("\\", "/").lstrip("/")
        p7["coverage_matrix_path"] = (
            rel if rel.startswith("docs/research_trail/") else f"docs/research_trail/{rel}"
        )
    return p7


def build_per_source_final_audit_b51(
    ev: ExecPlanEvidence | None = None,
    *,
    p7: dict[str, Any] | None = None,
    wave: str = "B51",
    predecessor_stamp: str = _B50_STAMP,
) -> dict[str, Any]:
    return _patch_wave(
        build_per_source_final_audit_b50(ev, p7=p7),
        wave=wave,
        predecessor_stamp=predecessor_stamp,
    )


def build_pertinence_202_split_b51(
    ev: ExecPlanEvidence | None = None,
    *,
    wave: str = "B51",
    predecessor_stamp: str = _B50_STAMP,
) -> dict[str, Any]:
    return _patch_wave(
        build_pertinence_202_split_b50(ev),
        wave=wave,
        predecessor_stamp=predecessor_stamp,
    )


def build_post_2026_resume_runbook_b51(
    *,
    stamp: str,
    wave: str = "B51",
    predecessor_stamp: str = _B50_STAMP,
) -> dict[str, Any]:
    campaign_path = PROJECT_ROOT / "configs/campaigns/sabesp_expansao_2026/campaign.yaml"
    campaign = yaml.safe_load(campaign_path.read_text(encoding="utf-8")) if campaign_path.is_file() else {}
    man_path = resolve_execution_manifest_path()
    manifest: dict[str, Any] = {}
    if man_path.is_file():
        manifest = json.loads(man_path.read_text(encoding="utf-8"))
    temporal = manifest_temporal_summary(manifest)
    man_rel = man_path.relative_to(PROJECT_ROOT).as_posix()
    cr = manifest_collection_round(manifest)
    wave_tag = wave.lower().replace(".", "")
    return {
        "schema_version": "temporal_resume_runbook_v2",
        "wave": wave,
        "stamp": stamp,
        "predecessor_stamp": predecessor_stamp,
        "planned_end": temporal["planned_end"],
        "effective_until": temporal["effective_until"],
        "observed_until": temporal["observed_until"],
        "candidate_temporal_cut": temporal["candidate_temporal_cut"],
        "temporal_manifest_prior": _TEMPORAL_MANIFEST_PRIOR,
        "temporal_manifest_current": _TEMPORAL_MANIFEST_CURRENT,
        "collection_execution_manifest": man_rel,
        "collection_round": cr,
        "full_reopen_authorized": False,
        "cli_commands": [
            {
                "purpose": f"Onda {wave} dry-run (sem mutações)",
                "command": (
                    "PYTHONPATH=. ./venv/bin/python "
                    f"modules/datasets/scripts/run_scientific_wave_b51.py --wave {wave} "
                    f"--predecessor-stamp {predecessor_stamp} --dry-run"
                ),
            },
            {
                "purpose": "Status fila operacional (contagens ao vivo)",
                "command": (
                    "PYTHONPATH=. ./venv/bin/python -m modules.scrapers.scripts."
                    "historical_collection_backlog status"
                ),
            },
            {
                "purpose": f"Backlog reconcile + generate all-years (janela desde 2022-05-02)",
                "command": (
                    "COLLECTION_EXECUTION_MANIFEST=configs/campaigns/sabesp_expansao_2026/"
                    "collection_execution_manifest_b50_20261210.json "
                    "PYTHONPATH=. ./venv/bin/python -m modules.scrapers.scripts."
                    "historical_collection_backlog generate --merge --all-years "
                    "--since 2022-05-02 "
                    "--manifest configs/campaigns/sabesp_expansao_2026/"
                    "collection_execution_manifest_b50_20261210.json"
                ),
            },
            {
                "purpose": "recovery em lotes (pass-mode singular)",
                "command": (
                    "PYTHONPATH=. ./venv/bin/python -m modules.scrapers.scripts."
                    "historical_collection_backlog run --max-jobs 3 "
                    "--pass-mode recovery --balance-sources"
                ),
            },
            {
                "purpose": "not_executed em lotes balanceados",
                "command": (
                    "PYTHONPATH=. ./venv/bin/python -m modules.scrapers.scripts."
                    "historical_collection_backlog run --max-jobs 3 "
                    "--pass-mode not_executed --balance-sources"
                ),
            },
            {
                "purpose": f"Consolidação documental sem mutar trilha P7 ({wave})",
                "command": (
                    "PYTHONPATH=. ./venv/bin/python modules/datasets/scripts/run_scientific_wave_b54.py "
                    f"--wave {wave} --only-consolidate --predecessor-stamp {predecessor_stamp} "
                    f"--date-stamp STAMP"
                ),
            },
            {
                "purpose": "Matriz sucessora (collection_round explícito)",
                "command": (
                    "PYTHONPATH=. ./venv/bin/python -c \"from modules.datasets.scientific_wave_ops "
                    "import materialize_coverage_matrix_successor; "
                    f"print(materialize_coverage_matrix_successor('STAMP', wave_tag='{wave_tag}'))\""
                ),
            },
        ],
        "december_incremental_workflow": {
            "observed_until": temporal["observed_until"],
            "planned_end": temporal["planned_end"],
            "policy": (
                "Antes de 31/12/2026 civil: não marcar dias futuros como vazios; "
                "após observed_until, retomar com not_executed/recovery nas células "
                "direcionadas em p7_coverage_reconciliation (dezembro parcial explícito)."
            ),
            "steps": [
                "historical_collection_backlog status",
                "run --pass-mode not_executed --balance-sources (células nunca tentadas)",
                "run --pass-mode recovery --balance-sources (recovery_incomplete)",
                f"run_scientific_wave_b54.py --wave {wave} --only-consolidate (trilha P7 imutável + overlay live)",
            ],
        },
    }


def _validate_predecessor_package(relpath: str) -> dict[str, Any]:
    """Audita o pacote predecessor sem reescrevê-lo (histórico imutável)."""
    from modules.datasets.scientific_wave_ops import missing_required_artifact_roles

    path = PROJECT_ROOT / relpath
    if not path.is_file():
        return {"path": relpath, "exists": False, "regression_detected": True}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {"path": relpath, "exists": True, "parse_ok": False, "regression_detected": True}
    index = payload.get("artifact_index") or {}
    missing = missing_required_artifact_roles(index if isinstance(index, dict) else {})
    return {
        "path": relpath,
        "exists": True,
        "wave": payload.get("wave"),
        "stamp": payload.get("stamp"),
        "artifact_index_size": len(index) if isinstance(index, dict) else 0,
        "artifact_roles_missing": missing,
        "declared_package_semantics_ok": payload.get("package_semantics_ok"),
        "regression_detected": bool(missing),
    }


def build_candidate_delivery_package_b51(
    *,
    stamp: str,
    compliance: dict[str, Any],
    artifact_paths: dict[str, str],
    ev: ExecPlanEvidence | None = None,
    p6: dict[str, Any] | None = None,
    sources: dict[str, Any] | None = None,
    wave_local_keys: frozenset[str] | None = None,
    wave: str = "B51",
    predecessor_stamp: str = _B50_STAMP,
    predecessor_package_stamp: str | None = None,
    predecessor_package_relpath: str | None = None,
) -> dict[str, Any]:
    pkg = build_candidate_delivery_package_b50(
        stamp=stamp,
        compliance=compliance,
        artifact_paths=artifact_paths,
        ev=ev,
        p6=p6,
        sources=sources,
        wave_local_keys=wave_local_keys,
    )
    temporal = manifest_temporal_summary()
    pkg["wave"] = wave
    if predecessor_package_relpath:
        pkg["predecessor_package"] = predecessor_package_relpath
    elif predecessor_package_stamp:
        pred_wave = _predecessor_package_wave(predecessor_package_stamp)
        pkg["predecessor_package"] = (
            f"docs/research_trail/candidate_delivery_package_{pred_wave}_{predecessor_package_stamp}.json"
        )
    else:
        pred = _B51_STAMP_PARTIAL if wave.upper() == "B52" else _B50_STAMP
        pred_wave = "b51" if wave.upper() == "B52" else "b50"
        pkg["predecessor_package"] = (
            f"docs/research_trail/candidate_delivery_package_{pred_wave}_{pred}.json"
        )
    pkg["predecessor_stamp"] = predecessor_stamp
    pkg["planned_end"] = temporal.get("planned_end")
    pkg["authorized_effective_until"] = temporal.get("effective_until")
    pkg["coverage_observed_until"] = temporal.get("observed_until")
    pkg["candidate_temporal_cut"] = temporal.get("candidate_temporal_cut")
    pkg["temporal_cut"] = (
        f"observed_until={temporal['observed_until']}; "
        f"candidate_ledger_cut={temporal['candidate_temporal_cut']}"
    )
    pkg["execution_manifest"] = temporal["manifest_path"]
    runbook_rel = artifact_paths.get("post_2026_resume_runbook")
    if runbook_rel:
        pkg["resume_runbook"] = runbook_rel
    artifact_paths_with_pred = dict(artifact_paths)
    artifact_paths_with_pred["predecessor_package"] = pkg["predecessor_package"]
    pkg["artifact_index"] = dict(artifact_paths_with_pred)
    pkg["predecessor_package_validation"] = _validate_predecessor_package(pkg["predecessor_package"])
    artifact_paths_with_pred["resume_runbook_field"] = pkg.get("resume_runbook")
    semantics = validate_delivery_semantics(
        wave=wave,
        stamp=stamp,
        p6=p6 or {},
        sources=sources or {},
        compliance=compliance,
        artifact_paths=artifact_paths_with_pred,
    )
    pkg["package_semantic_validation"] = semantics
    pkg["package_semantics_ok"] = bool(semantics.get("technical_semantics_ok")) and pkg.get(
        "package_integrity_ok"
    )
    return pkg


def delivery_package_markdown_b51(pkg: dict[str, Any]) -> str:
    return delivery_package_markdown_b50(pkg).replace("B.50", "B.51").replace("wave B50", "wave B51")