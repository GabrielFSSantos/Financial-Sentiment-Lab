"""Operações compartilhadas dos runners de onda científica (B.49+)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

from modules.datasets.exec_plan_evidence import resolve_trail_relpath
from modules.scrapers import PROJECT_ROOT
from modules.scrapers.benchmark.inventory import build_inventory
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


def materialize_coverage_matrix_successor(stamp: str, *, wave_tag: str = "b50") -> str:
    rel = f"global_coverage_matrix_{wave_tag}_recoleta_{stamp}.json"
    out = resolve_trail_relpath(rel)
    if out.is_file():
        return rel
    payload = build_matrix()
    payload["wave_label"] = wave_tag.upper()
    payload["matrix_successor_of"] = "global_coverage_matrix_b39_recoleta_20261210_001333.json"
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return rel


def run_backlog_ops(
    *,
    max_jobs: int,
    skip_run: bool,
    dry_run: bool,
) -> dict[str, Any]:
    py = sys.executable
    env = {**os.environ, "PYTHONPATH": str(PROJECT_ROOT)}
    result: dict[str, Any] = {"backlog_path": str(_OPERATIONAL_BACKLOG), "jobs_started": 0}
    if not _OPERATIONAL_BACKLOG.is_file():
        result["skipped"] = "operational_backlog_missing"
        return result
    if dry_run:
        result["dry_run"] = True
        result["mutating_steps_skipped"] = ["reconcile", "generate", "run"]
        return result
    for cmd in (
        [py, "-m", "modules.scrapers.scripts.historical_collection_backlog", "reconcile"],
        [
            py,
            "-m",
            "modules.scrapers.scripts.historical_collection_backlog",
            "generate",
            "--merge",
        ],
    ):
        proc = subprocess.run(cmd, cwd=PROJECT_ROOT, capture_output=True, text=True, env=env)
        result.setdefault("steps", []).append(
            {"cmd": " ".join(cmd), "exit_code": proc.returncode, "stdout_tail": (proc.stdout or "")[-500:]}
        )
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
    proc = subprocess.run(run_cmd, cwd=PROJECT_ROOT, capture_output=True, text=True, env=env)
    result.setdefault("steps", []).append(
        {
            "cmd": " ".join(run_cmd),
            "exit_code": proc.returncode,
            "stdout": proc.stdout,
            "stderr": proc.stderr,
        }
    )
    try:
        payload = json.loads(proc.stdout or "{}")
        result["jobs_started"] = int(payload.get("started") or 0)
    except json.JSONDecodeError:
        result["jobs_started"] = 0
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
    for key, relpath in artifact_paths.items():
        if "b48" in relpath.lower() and wave.upper() == "B50":
            checks.append(
                {
                    "id": f"artifact_wave_title_{key}",
                    "ok": False,
                    "detail": "artefato referencia onda B48",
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