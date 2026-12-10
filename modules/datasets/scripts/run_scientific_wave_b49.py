#!/usr/bin/env python3
"""Onda B.49 — execução operacional: P6/P7, OCR, backlog, pacote íntegro."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from modules.datasets.exec_plan_compliance import (
    build_exec_plan_compliance_matrix,
    compliance_matrix_markdown,
)
from modules.datasets.exec_plan_evidence import load_exec_plan_evidence
from modules.datasets.expansion_wave_b49 import (
    build_candidate_delivery_package_b49,
    build_p6_benchmark_inventory_b49,
    build_p7_coverage_reconciliation_b49,
    build_per_source_final_audit_b49,
    build_pertinence_202_split_b49,
    build_post_2026_resume_runbook_b49,
    delivery_package_markdown_b49,
    verify_source_contracts_b49,
)
from modules.datasets.institutional_recovery_b44 import (
    QUEUE_B39,
    build_recovery_diagnostics,
    build_recovery_execution,
)
from modules.datasets.pdf_runtime_validation import build_pdf_runtime_validation
from modules.scrapers import PROJECT_ROOT
from modules.scrapers.benchmark.inventory import build_inventory

_TRAIL = PROJECT_ROOT / "docs/research_trail"
_TZ = ZoneInfo("America/Sao_Paulo")
_B48_STAMP = "20261210_181518"
_EXEC_CANDIDATES = (
    Path.home() / "GitHub/Workspaces/projects/financial-sentiment-lab/exec.md",
    PROJECT_ROOT.parent / "Workspaces/projects/financial-sentiment-lab/exec.md",
)
_OPERATIONAL_BACKLOG = (
    PROJECT_ROOT / "data/campaigns/sabesp_expansao_2026/operational/historical_collection_backlog.json"
)


def _stamp_now() -> str:
    return datetime.now(_TZ).strftime("%Y%m%d_%H%M%S")


def _formation_reports() -> Path:
    alt = Path.home() / "GitHub/Workspaces/projects/financial-sentiment-lab/harness/stages/formation/reports"
    return alt if alt.is_dir() else _TRAIL


def _write_json(path: Path, payload: Any) -> None:
    if path.exists():
        raise SystemExit(f"refusing to overwrite: {path}")
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _hash_exec_plan() -> tuple[str | None, str | None]:
    for candidate in _EXEC_CANDIDATES:
        if candidate.is_file():
            digest = hashlib.sha256(candidate.read_bytes()).hexdigest()
            return digest, str(candidate)
    return None, None


def _l2_head_at_start() -> str | None:
    try:
        out = subprocess.check_output(
            ["git", "rev-parse", "HEAD"],
            cwd=PROJECT_ROOT,
            stderr=subprocess.DEVNULL,
            text=True,
        )
        return out.strip()
    except (subprocess.CalledProcessError, FileNotFoundError):
        return None


def _materialize_benchmark_inventory(stamp: str) -> str:
    rel = f"docs/research_trail/benchmark_inventory_individual_b49_{stamp}.json"
    out = PROJECT_ROOT / rel
    if out.is_file():
        return rel
    payload = build_inventory(
        sources_path=PROJECT_ROOT
        / "configs/campaigns/sabesp_expansao_2026/benchmark/inventory_sources.yaml",
        exame_audit_path=PROJECT_ROOT / "docs/research_trail/exame_editorial_audit_20261209.json",
        previous_inventory_path=PROJECT_ROOT
        / "docs/research_trail/benchmark_inventory_individual_20261210.json",
        family_registry_path=PROJECT_ROOT
        / "docs/research_trail/cvm_ri_document_families_20261210.json",
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return rel


def _run_backlog_ops(*, max_jobs: int, skip_run: bool) -> dict[str, Any]:
    py = sys.executable
    env = {**os.environ, "PYTHONPATH": str(PROJECT_ROOT)}  # type: ignore[name-defined]
    result: dict[str, Any] = {"backlog_path": str(_OPERATIONAL_BACKLOG), "jobs_started": 0}
    if not _OPERATIONAL_BACKLOG.is_file():
        result["skipped"] = "operational_backlog_missing"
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
    result["steps"].append(
        {"cmd": " ".join(run_cmd), "exit_code": proc.returncode, "stdout": proc.stdout, "stderr": proc.stderr}
    )
    try:
        payload = json.loads(proc.stdout or "{}")
        result["jobs_started"] = int(payload.get("started") or 0)
    except json.JSONDecodeError:
        result["jobs_started"] = 0
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--date-stamp", default=None)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--skip-backlog-run", action="store_true")
    parser.add_argument("--backlog-max-jobs", type=int, default=3)
    args = parser.parse_args()
    stamp = args.date_stamp or _stamp_now()
    head_before = _l2_head_at_start()
    exec_sha, exec_path = _hash_exec_plan()

    inv_rel = _materialize_benchmark_inventory(stamp)
    ev = load_exec_plan_evidence(benchmark_inventory_relpath=inv_rel)

    backlog_summary = _run_backlog_ops(max_jobs=args.backlog_max_jobs, skip_run=args.dry_run or args.skip_backlog_run)

    ocr_report = build_pdf_runtime_validation(wave="B49", stamp=stamp)
    recovery_diag = build_recovery_diagnostics(
        queue_path=QUEUE_B39,
        pdf_runtime_validation=ocr_report,
        attempt_recovery=True,
        wave="B49",
    )
    recovery_exec = build_recovery_execution(recovery_diag, wave="B49")

    sources = verify_source_contracts_b49(ev)
    p6 = build_p6_benchmark_inventory_b49(ev, inventory_relpath=inv_rel)
    p7 = build_p7_coverage_reconciliation_b49(ev)
    p9 = build_per_source_final_audit_b49(ev, p7=p7)
    pertinence = build_pertinence_202_split_b49(ev)
    runbook = build_post_2026_resume_runbook_b49()

    integrity_ok = bool((p6.get("integrity_gate") or {}).get("ok"))
    compliance = build_exec_plan_compliance_matrix(
        wave="B49",
        stamp=stamp,
        evidence=ev,
        exec_plan_sha256=exec_sha,
        sources_all_contract_pass=bool(sources.get("all_contract_registered")),
        p6_integrity_ok=integrity_ok,
    )

    artifact_paths = {
        "ledger": "docs/research_trail/scientific_candidate_ledger_b43_20261210_090650.jsonl",
        "consolidation_input": (
            "docs/research_trail/scientific_consolidation_input_manifest_b43_20261210_090650.json"
        ),
        "views_manifest": "docs/research_trail/scientific_corpus_views_manifest_b43_20261210_090650.json",
        "duplicate_families": "docs/research_trail/duplicate_group_evidence_b43_20261210_090650.json",
        "inventory_summary": "docs/research_trail/full_recollection_inventory_summary_b39_20261210_001333.json",
        "coverage_matrix": "docs/research_trail/global_coverage_matrix_b39_recoleta_20261210_001333.json",
        "freeze_readiness_b46": "docs/research_trail/candidate_freeze_readiness_b46_20261210_153000.json",
        "acceptance_b46": "docs/research_trail/b46_acceptance_results_20261210_153000.json",
        "benchmark_inventory_b49": inv_rel,
        "institutional_recovery_diagnostics": (
            f"docs/research_trail/institutional_recovery_diagnostics_b49_{stamp}.json"
        ),
        "institutional_recovery_execution": (
            f"docs/research_trail/institutional_recovery_execution_b49_{stamp}.json"
        ),
        "p7_backlog_execution": f"docs/research_trail/p7_backlog_execution_b49_{stamp}.json",
        "compliance_matrix": f"docs/research_trail/exec_plan_compliance_matrix_b49_{stamp}.json",
        "source_contract_verification": f"docs/research_trail/source_contract_verification_b49_{stamp}.json",
        "p6_benchmark_inventory": f"docs/research_trail/p6_benchmark_inventory_b49_{stamp}.json",
        "p7_coverage_reconciliation": f"docs/research_trail/p7_coverage_reconciliation_b49_{stamp}.json",
        "per_source_audit": f"docs/research_trail/per_source_final_audit_b49_{stamp}.json",
        "pertinence_split": f"docs/research_trail/pertinence_review_split_b49_{stamp}.json",
        "post_2026_resume_runbook": f"docs/research_trail/post_2026_resume_runbook_b49_{stamp}.json",
        "pdf_runtime_validation": f"docs/research_trail/pdf_runtime_validation_b49_{stamp}.json",
    }

    summary = {
        "stamp": stamp,
        "predecessor_b48": _B48_STAMP,
        "l2_head_at_runner_start": head_before,
        "exec_plan_sha256": exec_sha,
        "exec_plan_path": exec_path,
        "backlog_execution": backlog_summary,
        "ocr_runtime_functional": ocr_report.get("ocr_runtime_functional"),
        "recovery_pdf_resolved": recovery_diag.get("pdf_resolved_current_bytes_count"),
        "p7_directed_cells": p7.get("directed_cell_count"),
        "p7_not_executed": p7.get("not_executed_count"),
        "pertinence_id_sets_equal": pertinence.get("ledger_private_id_sets_equal"),
        "package_integrity_ok": None,
    }

    if args.dry_run:
        pkg_preview = build_candidate_delivery_package_b49(
            stamp=stamp,
            compliance=compliance,
            artifact_paths=artifact_paths,
            ev=ev,
        )
        summary["package_integrity_ok"] = pkg_preview.get("package_integrity_ok")
        summary["missing_artifacts_preview"] = pkg_preview.get("missing_artifacts_at_build")
        print(json.dumps(summary, indent=2))
        return 0

    outputs = {
        f"benchmark_inventory_individual_b49_{stamp}.json": json.loads(
            (PROJECT_ROOT / inv_rel).read_text(encoding="utf-8")
        )
        if (PROJECT_ROOT / inv_rel).is_file()
        else {},
        f"pdf_runtime_validation_b49_{stamp}.json": ocr_report,
        f"institutional_recovery_diagnostics_b49_{stamp}.json": recovery_diag,
        f"institutional_recovery_execution_b49_{stamp}.json": recovery_exec,
        f"p7_backlog_execution_b49_{stamp}.json": {
            "schema_version": "p7_backlog_execution_v1",
            "wave": "B49",
            "stamp": stamp,
            **backlog_summary,
        },
        f"source_contract_verification_b49_{stamp}.json": sources,
        f"p6_benchmark_inventory_b49_{stamp}.json": p6,
        f"p7_coverage_reconciliation_b49_{stamp}.json": p7,
        f"per_source_final_audit_b49_{stamp}.json": p9,
        f"pertinence_review_split_b49_{stamp}.json": pertinence,
        f"post_2026_resume_runbook_b49_{stamp}.json": runbook,
        f"exec_plan_compliance_matrix_b49_{stamp}.json": compliance,
    }
    for name, payload in outputs.items():
        if name.startswith("benchmark_inventory"):
            continue
        _write_json(_TRAIL / name, payload)

    package = build_candidate_delivery_package_b49(
        stamp=stamp,
        compliance=compliance,
        artifact_paths=artifact_paths,
        ev=ev,
    )
    _write_json(_TRAIL / f"candidate_delivery_package_b49_{stamp}.json", package)

    md_matrix = compliance_matrix_markdown(compliance)
    (_TRAIL / f"exec_plan_compliance_matrix_b49_{stamp}.md").write_text(md_matrix + "\n", encoding="utf-8")
    (_TRAIL / f"candidate_delivery_package_b49_{stamp}.md").write_text(
        delivery_package_markdown_b49(package) + "\n", encoding="utf-8"
    )

    date_slug = datetime.now(_TZ).strftime("%Y%m%d")
    harness_report = _formation_reports() / f"EXEC_PLAN_COMPLIANCE_B49_{date_slug}.md"
    harness_body = "\n".join(
        [
            "# Matriz de conformidade exec.md — B.49",
            "",
            f"**Stamp B.49:** `{stamp}` · **Baseline B.48:** `{_B48_STAMP}`",
            f"**L2 HEAD (início runner):** `{head_before}`",
            f"**exec.md sha256:** `{exec_sha}`",
            "",
            md_matrix,
            "",
            "## Gates B.49 (resumo)",
            "",
            f"- Jobs backlog iniciados: **{backlog_summary.get('jobs_started')}**",
            f"- Contratos fonte 14/14: **{sources.get('sources_contract_registered')}/14**",
            f"- P6 integridade: **{integrity_ok}**",
            f"- P7 direcionadas: **{p7.get('directed_cell_count')}** · not_executed: **{p7.get('not_executed_count')}**",
            f"- Pacote íntegro: **{package.get('package_integrity_ok')}**",
            f"- OCR runtime: **{ocr_report.get('ocr_runtime_functional')}**",
            f"- Pertinência IDs ledger==private: **{pertinence.get('ledger_private_id_sets_equal')}**",
        ]
    )
    harness_report.write_text(harness_body + "\n", encoding="utf-8")

    summary["package_integrity_ok"] = package.get("package_integrity_ok")
    print(json.dumps(summary, indent=2))
    ok = bool(sources.get("all_contract_registered")) and bool(package.get("package_integrity_ok"))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())