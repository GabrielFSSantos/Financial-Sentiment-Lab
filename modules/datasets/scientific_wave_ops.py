"""Operações compartilhadas dos runners de onda científica (B.49+)."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import hashlib

from modules.datasets.exec_plan_evidence import resolve_trail_relpath
from modules.scrapers import PROJECT_ROOT
from modules.scrapers.benchmark.inventory import build_inventory
from modules.scrapers.campaign.collection_execution_manifest import (
    load_execution_manifest,
    manifest_collection_round,
    manifest_temporal_summary,
    resolve_execution_manifest_path,
)
from modules.scrapers.scripts.build_global_coverage_matrix import build_matrix

_OPERATIONAL_BACKLOG = (
    PROJECT_ROOT / "data/campaigns/sabesp_expansao_2026/operational/historical_collection_backlog.json"
)
_TRAIL = PROJECT_ROOT / "docs/research_trail"
_BENCHMARK_DEFAULT = "benchmark_inventory_individual_20261210.json"


def benchmark_inventory_trail_name(*, wave_tag: str, stamp: str) -> str:
    return f"benchmark_inventory_individual_{wave_tag.lower()}_{stamp}.json"


def materialize_benchmark_inventory(
    stamp: str,
    *,
    wave_tag: str = "b49",
    dry_run: bool = False,
    fallback_relpath: str | None = None,
) -> str:
    """Retorna relpath **somente** sob docs/research_trail (contrato load_exec_plan_evidence)."""
    rel = benchmark_inventory_trail_name(wave_tag=wave_tag, stamp=stamp)
    out = resolve_trail_relpath(rel)
    if out.is_file():
        return rel
    if dry_run:

        def _norm(rel: str) -> str:
            text = rel.replace("\\", "/").lstrip("/")
            if text.startswith("docs/research_trail/"):
                return text[len("docs/research_trail/") :]
            return text

        for candidate in (
            fallback_relpath,
            benchmark_inventory_trail_name(wave_tag=wave_tag, stamp="20261210_194700"),
            _BENCHMARK_DEFAULT,
        ):
            if candidate and resolve_trail_relpath(_norm(candidate)).is_file():
                return _norm(candidate)
        return _BENCHMARK_DEFAULT
    payload = build_inventory(
        sources_path=PROJECT_ROOT
        / "configs/campaigns/sabesp_expansao_2026/benchmark/inventory_sources.yaml",
        exame_audit_path=PROJECT_ROOT / "docs/research_trail/exame_editorial_audit_20261209.json",
        previous_inventory_path=PROJECT_ROOT / resolve_trail_relpath(_BENCHMARK_DEFAULT),
        family_registry_path=PROJECT_ROOT
        / "docs/research_trail/cvm_ri_document_families_20261210.json",
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return rel


_B39_MATRIX_REL = "global_coverage_matrix_b39_recoleta_20261210_001333.json"


def _cell_state_key(cell: dict[str, Any]) -> tuple[str, int, int]:
    return (
        str(cell.get("source") or ""),
        int(cell.get("year") or 0),
        int(cell.get("month") or 0),
    )


def _load_json_path(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


def _read_p7_matrix_path(p7_relpath: str) -> str | None:
    path = (
        resolve_trail_relpath(p7_relpath)
        if p7_relpath.startswith("docs/")
        else PROJECT_ROOT / p7_relpath
    )
    return (_load_json_path(path).get("coverage_matrix_path") or None)


def summarize_matrix_diff(
    predecessor: dict[str, Any], successor: dict[str, Any]
) -> dict[str, Any]:
    """Diff célula a célula (estado consolidado) entre matrizes."""
    prev = {_cell_state_key(c): str(c.get("consolidated_state") or "") for c in predecessor.get("cells") or []}
    succ = {_cell_state_key(c): str(c.get("consolidated_state") or "") for c in successor.get("cells") or []}
    keys = set(prev) | set(succ)
    changed: list[dict[str, Any]] = []
    for key in sorted(keys):
        p_st, s_st = prev.get(key), succ.get(key)
        if p_st != s_st:
            changed.append(
                {
                    "source": key[0],
                    "year": key[1],
                    "month": key[2],
                    "predecessor_state": p_st,
                    "successor_state": s_st,
                }
            )
    return {
        "predecessor_cells": len(prev),
        "successor_cells": len(succ),
        "changed_cells": len(changed),
        "changed_sample": changed[:40],
    }


def materialize_coverage_matrix_successor(
    stamp: str,
    *,
    wave_tag: str = "b51",
    collection_round: str | None = None,
    manifest_path: str | None = None,
) -> str:
    man = load_execution_manifest(manifest_path)
    cr = collection_round or manifest_collection_round(man)
    rel = f"global_coverage_matrix_{wave_tag}_recoleta_{stamp}.json"
    out = resolve_trail_relpath(rel)
    if out.is_file():
        return rel
    payload = build_matrix(collection_round=cr)
    payload["wave_label"] = wave_tag.upper()
    payload["collection_round"] = cr
    payload["execution_manifest"] = resolve_execution_manifest_path(manifest_path).relative_to(
        PROJECT_ROOT
    ).as_posix()
    payload["temporal"] = manifest_temporal_summary(man)
    payload["matrix_successor_of"] = _B39_MATRIX_REL
    b39_path = resolve_trail_relpath(_B39_MATRIX_REL)
    if b39_path.is_file():
        predecessor = json.loads(b39_path.read_text(encoding="utf-8"))
        payload["predecessor_matrix_diff"] = summarize_matrix_diff(predecessor, payload)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return rel


def run_backlog_ops(
    *,
    max_jobs: int,
    skip_run: bool,
    dry_run: bool,
    manifest_path: str | None = None,
    max_batches: int = 3,
) -> dict[str, Any]:
    py = sys.executable
    man_rel = resolve_execution_manifest_path(manifest_path).relative_to(PROJECT_ROOT).as_posix()
    env = {
        **os.environ,
        "PYTHONPATH": str(PROJECT_ROOT),
        "COLLECTION_EXECUTION_MANIFEST": str(resolve_execution_manifest_path(manifest_path)),
    }
    result: dict[str, Any] = {
        "backlog_path": str(_OPERATIONAL_BACKLOG),
        "jobs_started": 0,
        "execution_manifest": man_rel,
    }
    if not _OPERATIONAL_BACKLOG.is_file():
        result["error"] = "operational_backlog_missing"
        result["ok"] = False
        return result
    if dry_run:
        result["dry_run"] = True
        result["mutating_steps_skipped"] = ["reconcile", "generate", "run"]
        result["ok"] = True
        return result
    prelude = [
        [py, "-m", "modules.scrapers.scripts.historical_collection_backlog", "reconcile"],
        [
            py,
            "-m",
            "modules.scrapers.scripts.historical_collection_backlog",
            "generate",
            "--merge",
            "--all-years",
            "--manifest",
            man_rel,
        ],
    ]
    result["ok"] = True
    for cmd in prelude:
        proc = subprocess.run(cmd, cwd=PROJECT_ROOT, capture_output=True, text=True, env=env)
        step = {
            "cmd": " ".join(cmd),
            "exit_code": proc.returncode,
            "stdout_tail": (proc.stdout or "")[-500:],
            "stderr_tail": (proc.stderr or "")[-300:],
        }
        result.setdefault("steps", []).append(step)
        if proc.returncode != 0:
            result["ok"] = False
            result["error"] = f"backlog_step_failed:{cmd[3] if len(cmd) > 3 else 'unknown'}"
            return result
    if skip_run:
        result["run_skipped"] = True
        return result
    run_cmd = [
        py,
        "-m",
        "modules.scrapers.scripts.historical_collection_backlog",
        "run",
        "--max-jobs",
        str(max_jobs),
        "--pass-mode",
        "not_executed",
        "--balance-sources",
    ]
    batches = max(1, int(max_batches))
    total_started = 0
    for batch_idx in range(batches):
        proc = subprocess.run(run_cmd, cwd=PROJECT_ROOT, capture_output=True, text=True, env=env)
        result.setdefault("steps", []).append(
            {
                "cmd": " ".join(run_cmd),
                "batch": batch_idx + 1,
                "exit_code": proc.returncode,
                "stdout": proc.stdout,
                "stderr": proc.stderr,
            }
        )
        if proc.returncode != 0:
            result["ok"] = False
            result["error"] = "backlog_run_failed"
            break
        try:
            payload = json.loads(proc.stdout or "{}")
            started = int(payload.get("started") or 0)
        except json.JSONDecodeError:
            started = 0
        total_started += started
        if started == 0:
            break
    result["jobs_started"] = total_started
    return result


def classify_runner_exit(
    *,
    dry_run: bool,
    integrity_ok: bool,
    all_contract_registered: bool,
    package_integrity_ok: bool,
    scientific_approved: bool,
) -> tuple[int, str]:
    """1 = falha técnica; 2 = técnico ok, científico pendente; 0 = tudo ok."""
    if dry_run:
        if integrity_ok and all_contract_registered:
            return 0, "dry_run_preview_ok"
        return 1, "dry_run_technical_preview_failed"

    technical_ok = integrity_ok and all_contract_registered and package_integrity_ok
    if not technical_ok:
        return 1, "technical_failure"
    if not scientific_approved:
        return 2, "scientific_pending"
    return 0, "complete"


def validate_delivery_semantics(
    *,
    wave: str,
    stamp: str,
    p6: dict[str, Any],
    sources: dict[str, Any],
    compliance: dict[str, Any],
    artifact_paths: dict[str, str],
) -> dict[str, Any]:
    integrity = p6.get("integrity_gate") or {}
    scientific = p6.get("scientific_gate") or {}
    checks: list[dict[str, Any]] = [
        {
            "id": "wave_label",
            "ok": str(p6.get("wave") or "").upper() == wave.upper(),
        },
        {
            "id": "p6_schema",
            "ok": p6.get("schema_version") == "p6_benchmark_inventory_v1",
        },
        {
            "id": "integrity_gate",
            "ok": bool(integrity.get("ok")),
        },
        {
            "id": "sources_contract_14",
            "ok": bool(sources.get("all_contract_registered")),
        },
        {
            "id": "compliance_schema",
            "ok": (compliance.get("schema_version") or "").startswith("exec_plan_compliance"),
        },
        {
            "id": "scientific_approved",
            "ok": bool(scientific.get("approved")),
            "scientific_only": True,
        },
    ]
    cov_artifact = artifact_paths.get("coverage_matrix")
    p7_artifact = artifact_paths.get("p7_coverage_reconciliation")
    if cov_artifact and p7_artifact:
        cov_path = (
            resolve_trail_relpath(cov_artifact.replace("docs/research_trail/", ""))
            if cov_artifact.startswith("docs/")
            else PROJECT_ROOT / cov_artifact
        )
        checks.append(
            {
                "id": "coverage_matrix_materialized",
                "ok": cov_path.is_file()
                and bool(_load_json_path(cov_path).get("matrix_cells_content_sha256")),
            }
        )
        if cov_path.is_file():
            checks.append(
                {
                    "id": "coverage_matrix_file_hash",
                    "ok": True,
                    "sha256": hashlib.sha256(cov_path.read_bytes()).hexdigest(),
                }
            )
        p7_matrix = _read_p7_matrix_path(p7_artifact)
        checks.append(
            {
                "id": "p7_points_at_successor_matrix",
                "ok": p7_matrix == cov_artifact,
                "expected": cov_artifact,
                "actual": p7_matrix,
            }
        )
    temporal = manifest_temporal_summary()
    checks.append(
        {
            "id": "temporal_observed_until_not_future",
            "ok": temporal.get("observed_until", "") <= temporal.get("planned_end", ""),
        }
    )
    for key, relpath in artifact_paths.items():
        stale_wave = re.search(r"_b4[0-8]_", relpath.lower())
        if stale_wave and wave.upper() not in relpath.upper():
            checks.append(
                {
                    "id": f"artifact_wave_title_{key}",
                    "ok": False,
                    "detail": f"artefato referencia onda anterior: {relpath}",
                }
            )
        elif stamp not in relpath and key.endswith(("_b49", "benchmark_inventory_b49")):
            continue
        elif stamp in relpath or key in {
            "ledger",
            "consolidation_input",
            "views_manifest",
            "duplicate_families",
            "inventory_summary",
            "freeze_readiness_b46",
            "acceptance_b46",
        }:
            checks.append(
                {
                    "id": f"artifact_exists_{key}",
                    "ok": resolve_trail_relpath(relpath).is_file()
                    if relpath.startswith("docs/")
                    else (PROJECT_ROOT / relpath).is_file(),
                }
            )
    technical_checks = [c for c in checks if not c.get("scientific_only")]
    scientific_checks = [c for c in checks if c.get("scientific_only")]
    return {
        "wave": wave,
        "stamp": stamp,
        "technical_semantics_ok": all(c["ok"] for c in technical_checks),
        "scientific_semantics_ok": all(c["ok"] for c in scientific_checks),
        "checks": checks,
    }