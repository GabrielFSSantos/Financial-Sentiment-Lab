#!/usr/bin/env python3
"""Onda B.51 — manifesto explícito, matriz com collection_round, backlog multi-lote."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from modules.datasets.exec_plan_compliance import (
    build_exec_plan_compliance_matrix,
    compliance_matrix_markdown,
)
from modules.datasets.exec_plan_evidence import load_exec_plan_evidence
from modules.datasets.expansion_wave_b51 import (
    build_candidate_delivery_package_b51,
    build_p6_benchmark_inventory_b51,
    build_p7_coverage_reconciliation_b51,
    build_per_source_final_audit_b51,
    build_pertinence_202_split_b51,
    build_post_2026_resume_runbook_b51,
    delivery_package_markdown_b51,
    verify_source_contracts_b51,
)
from modules.datasets.institutional_recovery_b44 import (
    QUEUE_B39,
    build_recovery_diagnostics,
    build_recovery_execution,
)
from modules.datasets.pdf_runtime_validation import build_pdf_runtime_validation
from modules.datasets.scientific_wave_ops import (
    classify_runner_exit,
    materialize_benchmark_inventory,
    materialize_coverage_matrix_successor,
    run_backlog_ops,
)
from modules.scrapers import PROJECT_ROOT

_TRAIL = PROJECT_ROOT / "docs/research_trail"
_TZ = ZoneInfo("America/Sao_Paulo")
_B50_STAMP = "20261210_210500"
_MANIFEST_REL = "configs/campaigns/sabesp_expansao_2026/collection_execution_manifest_b50_20261210.json"
_EXEC_CANDIDATES = (
    Path.home() / "GitHub/Workspaces/projects/financial-sentiment-lab/exec.md",
    PROJECT_ROOT.parent / "Workspaces/projects/financial-sentiment-lab/exec.md",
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


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--date-stamp", default=None)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--skip-backlog-run", action="store_true")
    parser.add_argument("--backlog-max-jobs", type=int, default=3)
    parser.add_argument("--backlog-batches", type=int, default=3)
    args = parser.parse_args()
    stamp = args.date_stamp or _stamp_now()
    head_before = _l2_head_at_start()
    exec_sha, exec_path = _hash_exec_plan()

    inv_rel = materialize_benchmark_inventory(
        stamp,
        wave_tag="b51",
        dry_run=args.dry_run,
        fallback_relpath=f"benchmark_inventory_individual_b50_{_B50_STAMP}.json",
    )

    backlog_summary = run_backlog_ops(
        max_jobs=args.backlog_max_jobs,
        skip_run=args.skip_backlog_run,
        dry_run=args.dry_run,
        manifest_path=_MANIFEST_REL,
        max_batches=args.backlog_batches,
    )

    cov_rel: str | None = None
    if not args.dry_run:
        cov_rel = materialize_coverage_matrix_successor(stamp, wave_tag="b51")

    ev = load_exec_plan_evidence(
        benchmark_inventory_relpath=inv_rel,
        coverage_matrix_relpath=cov_rel,
    )

    ocr_report = build_pdf_runtime_validation(wave="B51", stamp=stamp)
    recovery_diag = build_recovery_diagnostics(
        queue_path=QUEUE_B39,
        pdf_runtime_validation=ocr_report,
        attempt_recovery=not args.dry_run,
        wave="B51",
    )
    recovery_exec = build_recovery_execution(recovery_diag, wave="B51")

    sources = verify_source_contracts_b51(ev)
    p6 = build_p6_benchmark_inventory_b51(ev, inventory_relpath=inv_rel)
    p7 = build_p7_coverage_reconciliation_b51(ev, coverage_matrix_relpath=cov_rel)
    p9 = build_per_source_final_audit_b51(ev, p7=p7)
    pertinence = build_pertinence_202_split_b51(ev)
    runbook = build_post_2026_resume_runbook_b51(stamp=stamp)

    integrity_ok = bool((p6.get("integrity_gate") or {}).get("ok"))
    scientific_approved = bool((p6.get("scientific_gate") or {}).get("approved"))
    compliance = build_exec_plan_compliance_matrix(
        wave="B51",
        stamp=stamp,
        evidence=ev,
        exec_plan_sha256=exec_sha,
        sources_all_contract_pass=bool(sources.get("all_contract_registered")),
        p6_integrity_ok=integrity_ok,
    )

    cov_artifact = (
        f"docs/research_trail/{cov_rel}"
        if cov_rel
        else "docs/research_trail/global_coverage_matrix_b39_recoleta_20261210_001333.json"
    )
    artifact_paths = {
        "ledger": "docs/research_trail/scientific_candidate_ledger_b43_20261210_090650.jsonl",
        "consolidation_input": (
            "docs/research_trail/scientific_consolidation_input_manifest_b43_20261210_090650.json"
        ),
        "views_manifest": "docs/research_trail/scientific_corpus_views_manifest_b43_20261210_090650.json",
        "duplicate_families": "docs/research_trail/duplicate_group_evidence_b43_20261210_090650.json",
        "inventory_summary": "docs/research_trail/full_recollection_inventory_summary_b39_20261210_001333.json",
        "coverage_matrix": cov_artifact,
        "freeze_readiness_b46": "docs/research_trail/candidate_freeze_readiness_b46_20261210_153000.json",
        "acceptance_b46": "docs/research_trail/b46_acceptance_results_20261210_153000.json",
        "benchmark_inventory_b51": f"docs/research_trail/{inv_rel}",
        "institutional_recovery_diagnostics": (
            f"docs/research_trail/institutional_recovery_diagnostics_b51_{stamp}.json"
        ),
        "institutional_recovery_execution": (
            f"docs/research_trail/institutional_recovery_execution_b51_{stamp}.json"
        ),
        "p7_backlog_execution": f"docs/research_trail/p7_backlog_execution_b51_{stamp}.json",
        "compliance_matrix": f"docs/research_trail/exec_plan_compliance_matrix_b51_{stamp}.json",
        "source_contract_verification": f"docs/research_trail/source_contract_verification_b51_{stamp}.json",
        "p6_benchmark_inventory": f"docs/research_trail/p6_benchmark_inventory_b51_{stamp}.json",
        "p7_coverage_reconciliation": f"docs/research_trail/p7_coverage_reconciliation_b51_{stamp}.json",
        "per_source_audit": f"docs/research_trail/per_source_final_audit_b51_{stamp}.json",
        "pertinence_split": f"docs/research_trail/pertinence_review_split_b51_{stamp}.json",
        "post_2026_resume_runbook": f"docs/research_trail/post_2026_resume_runbook_b51_{stamp}.json",
        "pdf_runtime_validation": f"docs/research_trail/pdf_runtime_validation_b51_{stamp}.json",
    }

    wave_local = frozenset(
        {
            "compliance_matrix",
            "source_contract_verification",
            "p6_benchmark_inventory",
            "p7_coverage_reconciliation",
            "per_source_audit",
            "pertinence_split",
            "post_2026_resume_runbook",
            "pdf_runtime_validation",
            "institutional_recovery_diagnostics",
            "institutional_recovery_execution",
            "p7_backlog_execution",
            "benchmark_inventory_b51",
        }
    )

    summary = {
        "stamp": stamp,
        "predecessor_b50": _B50_STAMP,
        "l2_head_at_runner_start": head_before,
        "exec_plan_sha256": exec_sha,
        "exec_plan_path": exec_path,
        "backlog_execution": backlog_summary,
        "coverage_matrix_relpath": cov_rel,
        "ocr_runtime_functional": ocr_report.get("ocr_runtime_functional"),
        "recovery_pdf_resolved": recovery_diag.get("pdf_resolved_current_bytes_count"),
        "p7_directed_cells": p7.get("directed_cell_count"),
        "p7_not_executed": p7.get("not_executed_count"),
        "pertinence_id_sets_equal": pertinence.get("ledger_private_id_sets_equal"),
        "p6_integrity_ok": integrity_ok,
        "p6_scientific_approved": scientific_approved,
        "package_integrity_ok": None,
    }

    if args.dry_run:
        pkg_preview = build_candidate_delivery_package_b51(
            stamp=stamp,
            compliance=compliance,
            artifact_paths=artifact_paths,
            ev=ev,
            p6=p6,
            sources=sources,
            wave_local_keys=wave_local,
        )
        summary["package_integrity_ok"] = pkg_preview.get("package_integrity_ok")
        summary["package_semantics_ok"] = pkg_preview.get("package_semantics_ok")
        code, reason = classify_runner_exit(
            dry_run=True,
            integrity_ok=integrity_ok,
            all_contract_registered=bool(sources.get("all_contract_registered")),
            package_integrity_ok=bool(pkg_preview.get("package_integrity_ok")),
            scientific_approved=scientific_approved,
        )
        summary["runner_exit_code"] = code
        summary["runner_exit_reason"] = reason
        print(json.dumps(summary, indent=2))
        return code

    outputs = {
        f"pdf_runtime_validation_b51_{stamp}.json": ocr_report,
        f"institutional_recovery_diagnostics_b51_{stamp}.json": recovery_diag,
        f"institutional_recovery_execution_b51_{stamp}.json": recovery_exec,
        f"p7_backlog_execution_b51_{stamp}.json": {
            "schema_version": "p7_backlog_execution_v1",
            "wave": "B51",
            "stamp": stamp,
            **backlog_summary,
        },
        f"source_contract_verification_b51_{stamp}.json": sources,
        f"p6_benchmark_inventory_b51_{stamp}.json": p6,
        f"p7_coverage_reconciliation_b51_{stamp}.json": p7,
        f"per_source_final_audit_b51_{stamp}.json": p9,
        f"pertinence_review_split_b51_{stamp}.json": pertinence,
        f"post_2026_resume_runbook_b51_{stamp}.json": runbook,
        f"exec_plan_compliance_matrix_b51_{stamp}.json": compliance,
    }
    for name, payload in outputs.items():
        if name.startswith("benchmark_inventory") or name.startswith("global_coverage_matrix"):
            continue
        _write_json(_TRAIL / name, payload)

    package = build_candidate_delivery_package_b51(
        stamp=stamp,
        compliance=compliance,
        artifact_paths=artifact_paths,
        ev=ev,
        p6=p6,
        sources=sources,
        wave_local_keys=wave_local,
    )
    _write_json(_TRAIL / f"candidate_delivery_package_b51_{stamp}.json", package)

    md_matrix = compliance_matrix_markdown(compliance)
    (_TRAIL / f"exec_plan_compliance_matrix_b51_{stamp}.md").write_text(md_matrix + "\n", encoding="utf-8")
    (_TRAIL / f"candidate_delivery_package_b51_{stamp}.md").write_text(
        delivery_package_markdown_b51(package) + "\n", encoding="utf-8"
    )

    date_slug = datetime.now(_TZ).strftime("%Y%m%d")
    harness_report = _formation_reports() / f"EXEC_PLAN_COMPLIANCE_B51_{date_slug}.md"
    harness_body = "\n".join(
        [
            "# Matriz de conformidade exec.md — B.51",
            "",
            f"**Stamp B.51:** `{stamp}` · **Baseline B.50:** `{_B50_STAMP}`",
            f"**L2 HEAD (início runner):** `{head_before}`",
            f"**exec.md sha256:** `{exec_sha}`",
            "",
            md_matrix,
            "",
            "## Gates B.51 (resumo)",
            "",
            f"- Jobs backlog iniciados: **{backlog_summary.get('jobs_started')}**",
            f"- Contratos fonte 14/14: **{sources.get('sources_contract_registered')}/14**",
            f"- P6 integridade: **{integrity_ok}** · científico approved: **{scientific_approved}**",
            f"- Matriz cobertura: `{cov_rel or 'b39 baseline'}`",
            f"- Pacote íntegro: **{package.get('package_integrity_ok')}** · semântica: **{package.get('package_semantics_ok')}**",
        ]
    )
    harness_report.write_text(harness_body + "\n", encoding="utf-8")

    summary["package_integrity_ok"] = package.get("package_integrity_ok")
    summary["package_semantics_ok"] = package.get("package_semantics_ok")
    code, reason = classify_runner_exit(
        dry_run=False,
        integrity_ok=integrity_ok,
        all_contract_registered=bool(sources.get("all_contract_registered")),
        package_integrity_ok=bool(package.get("package_integrity_ok")),
        scientific_approved=scientific_approved,
    )
    summary["runner_exit_code"] = code
    summary["runner_exit_reason"] = reason
    print(json.dumps(summary, indent=2))
    return code


if __name__ == "__main__":
    raise SystemExit(main())