#!/usr/bin/env python3
"""Ondas B.51+ — manifesto explícito, modos operacionais e backlog resiliente."""

from __future__ import annotations

import argparse
import hashlib
import json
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
from modules.datasets.exec_plan_evidence import load_exec_plan_evidence, resolve_trail_relpath
from modules.datasets.expansion_wave_b49 import _reload_inventory_on_ev
from modules.datasets.expansion_wave_b51 import (
    _predecessor_package_wave,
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
    benchmark_inventory_trail_name,
    build_backlog_summary_for_consolidate,
    classify_runner_exit,
    materialize_benchmark_inventory,
    materialize_coverage_matrix_successor,
    run_backlog_ops,
    summarize_operational_backlog,
)
from modules.scrapers import PROJECT_ROOT

_TRAIL = PROJECT_ROOT / "docs/research_trail"
_OPERATIONAL_CK_DIR = (
    PROJECT_ROOT / "data/campaigns/sabesp_expansao_2026/operational/p7_backlog_checkpoints"
)
_TZ = ZoneInfo("America/Sao_Paulo")
_B50_STAMP = "20261210_210500"
_B51_PARTIAL_STAMP = "20261210_223000"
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


def _atomic_write_json(path: Path, payload: Any) -> None:
    if path.exists():
        raise SystemExit(f"refusing to overwrite: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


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


def _wave_tag(wave: str) -> str:
    return wave.lower().replace(".", "")


def _default_predecessor(wave: str) -> str:
    w = wave.upper()
    if w == "B58":
        return "20261212_190409"
    if w == "B57":
        return "20261211_143859"
    if w == "B56":
        return "20261211_031519"
    if w == "B55":
        return "20261211_012000"
    if w == "B54":
        return "20261211_012000"
    if w == "B53":
        return "20261210_233000"
    if w == "B52":
        return _B51_PARTIAL_STAMP
    return _B50_STAMP


def _resolve_inventory_rel(
    stamp: str,
    *,
    wave_tag: str,
    dry_run: bool,
    reuse_inventory_stamp: str | None,
    predecessor_stamp: str,
) -> str:
    if reuse_inventory_stamp:
        rel = benchmark_inventory_trail_name(wave_tag=wave_tag, stamp=reuse_inventory_stamp)
        if resolve_trail_relpath(rel).is_file():
            return rel
        b51_carry = benchmark_inventory_trail_name(wave_tag="b51", stamp=reuse_inventory_stamp)
        if resolve_trail_relpath(b51_carry).is_file():
            return b51_carry
    return materialize_benchmark_inventory(
        stamp,
        wave_tag=wave_tag,
        dry_run=dry_run,
        fallback_relpath=f"benchmark_inventory_individual_b51_{_B51_PARTIAL_STAMP}.json"
        if wave_tag == "b52"
        else f"benchmark_inventory_individual_b50_{_B50_STAMP}.json",
    )


def _artifact_wave_prefix(wave: str) -> str:
    return _wave_tag(wave)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wave", default="B51", help="Rótulo da onda (B51, B52, …)")
    parser.add_argument("--date-stamp", default=None)
    parser.add_argument("--predecessor-stamp", default=None)
    parser.add_argument("--reuse-inventory-stamp", default=None, help="Não recriar inventário (retomada)")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--only-consolidate", action="store_true", help="Só artefatos/Pacote; sem backlog")
    parser.add_argument("--only-backlog", action="store_true", help="Só reconcile/generate/run; sem pacote")
    parser.add_argument("--skip-backlog-run", action="store_true")
    parser.add_argument(
        "--skip-backlog-generate",
        action="store_true",
        help="Não rodar generate --merge (ex.: consolidação após B.51)",
    )
    parser.add_argument("--skip-backlog-reconcile", action="store_true")
    parser.add_argument("--backlog-max-jobs", type=int, default=3)
    parser.add_argument("--backlog-batches", type=int, default=3)
    parser.add_argument(
        "--backlog-pass-modes",
        default="not_executed",
        help="Modos separados por vírgula (not_executed,recovery,any)",
    )
    args = parser.parse_args()

    wave = args.wave.upper()
    wave_tag = _wave_tag(wave)
    stamp = args.date_stamp or _stamp_now()
    predecessor = args.predecessor_stamp or _default_predecessor(wave)
    predecessor_pkg_rel = (
        f"docs/research_trail/candidate_delivery_package_{_predecessor_package_wave(predecessor)}_{predecessor}.json"
    )
    head_before = _l2_head_at_start()
    exec_sha, exec_path = _hash_exec_plan()
    pass_modes = [m.strip() for m in args.backlog_pass_modes.split(",") if m.strip()]
    ck_path = None
    if not args.dry_run:
        _OPERATIONAL_CK_DIR.mkdir(parents=True, exist_ok=True)
        ck_path = _OPERATIONAL_CK_DIR / f"p7_backlog_execution_{wave_tag}_{stamp}.json"
    progress_log = (
        PROJECT_ROOT
        / f"outputs/campaigns/sabesp_expansao_2026/scrape/backlog_logs/wave_runner_{wave_tag}_{stamp}.log"
    )

    backlog_summary: dict[str, Any] = {"ok": True, "skipped": True}
    if not args.only_consolidate:
        backlog_summary = run_backlog_ops(
            max_jobs=args.backlog_max_jobs,
            skip_run=args.skip_backlog_run or args.only_consolidate,
            dry_run=args.dry_run,
            manifest_path=_MANIFEST_REL,
            max_batches=args.backlog_batches,
            skip_reconcile=args.skip_backlog_reconcile,
            skip_generate=args.skip_backlog_generate,
            checkpoint_path=None if args.dry_run else ck_path,
            pass_modes=pass_modes,
            progress_log_path=progress_log,
        )
    elif args.only_consolidate:
        backlog_summary = build_backlog_summary_for_consolidate(
            wave_tag=wave_tag,
            predecessor_stamp=predecessor,
            pass_modes=pass_modes,
        )

    if args.only_backlog:
        summary = {
            "stamp": stamp,
            "wave": wave,
            "predecessor_stamp": predecessor,
            "backlog_execution": backlog_summary,
            "runner_exit_code": 0 if backlog_summary.get("ok") else 1,
            "runner_exit_reason": (
                "backlog_only_ok" if backlog_summary.get("ok") else "backlog_technical_failure"
            ),
        }
        print(json.dumps(summary, indent=2))
        return 0 if backlog_summary.get("ok") else 1

    inv_rel = _resolve_inventory_rel(
        stamp,
        wave_tag=wave_tag,
        dry_run=args.dry_run,
        reuse_inventory_stamp=args.reuse_inventory_stamp or (
            _B51_PARTIAL_STAMP if wave.upper() == "B52" else None
        ),
        predecessor_stamp=predecessor,
    )

    cov_rel: str | None = None
    if not args.dry_run:
        cov_rel = materialize_coverage_matrix_successor(
            stamp,
            wave_tag=wave_tag,
            manifest_path=_MANIFEST_REL,
        )

    ev = load_exec_plan_evidence(
        benchmark_inventory_relpath=inv_rel,
        coverage_matrix_relpath=cov_rel,
    )
    _reload_inventory_on_ev(ev, inv_rel)

    ocr_report = build_pdf_runtime_validation(wave=wave, stamp=stamp)
    recovery_diag = build_recovery_diagnostics(
        queue_path=QUEUE_B39,
        pdf_runtime_validation=ocr_report,
        attempt_recovery=not args.dry_run and not args.only_consolidate,
        wave=wave,
    )
    recovery_exec = build_recovery_execution(recovery_diag, wave=wave)

    kw = {"wave": wave, "predecessor_stamp": predecessor}
    sources = verify_source_contracts_b51(ev, **kw)
    p6 = build_p6_benchmark_inventory_b51(ev, inventory_relpath=inv_rel, **kw)
    p7 = build_p7_coverage_reconciliation_b51(ev, coverage_matrix_relpath=cov_rel, **kw)
    p9 = build_per_source_final_audit_b51(ev, p7=p7, **kw)
    pertinence = build_pertinence_202_split_b51(ev, **kw)
    runbook = build_post_2026_resume_runbook_b51(stamp=stamp, **kw)

    integrity_ok = bool((p6.get("integrity_gate") or {}).get("ok"))
    scientific_approved = bool((p6.get("scientific_gate") or {}).get("approved"))
    compliance = build_exec_plan_compliance_matrix(
        wave=wave,
        stamp=stamp,
        evidence=ev,
        exec_plan_sha256=exec_sha,
        sources_all_contract_pass=bool(sources.get("all_contract_registered")),
        p6_integrity_ok=integrity_ok,
    )

    prefix = _artifact_wave_prefix(wave)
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
        f"benchmark_inventory_{prefix}": f"docs/research_trail/{inv_rel}",
        "institutional_recovery_diagnostics": (
            f"docs/research_trail/institutional_recovery_diagnostics_{prefix}_{stamp}.json"
        ),
        "institutional_recovery_execution": (
            f"docs/research_trail/institutional_recovery_execution_{prefix}_{stamp}.json"
        ),
        "p7_backlog_execution": f"docs/research_trail/p7_backlog_execution_{prefix}_{stamp}.json",
        "compliance_matrix": f"docs/research_trail/exec_plan_compliance_matrix_{prefix}_{stamp}.json",
        "source_contract_verification": (
            f"docs/research_trail/source_contract_verification_{prefix}_{stamp}.json"
        ),
        "p6_benchmark_inventory": f"docs/research_trail/p6_benchmark_inventory_{prefix}_{stamp}.json",
        "p7_coverage_reconciliation": (
            f"docs/research_trail/p7_coverage_reconciliation_{prefix}_{stamp}.json"
        ),
        "per_source_audit": f"docs/research_trail/per_source_final_audit_{prefix}_{stamp}.json",
        "pertinence_split": f"docs/research_trail/pertinence_review_split_{prefix}_{stamp}.json",
        "post_2026_resume_runbook": f"docs/research_trail/post_2026_resume_runbook_{prefix}_{stamp}.json",
        "pdf_runtime_validation": f"docs/research_trail/pdf_runtime_validation_{prefix}_{stamp}.json",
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
            f"benchmark_inventory_{prefix}",
        }
    )

    backlog_ok = bool(backlog_summary.get("ok", True))
    backlog_partial = bool(
        backlog_summary.get("partial_work_remaining")
        or (backlog_summary.get("jobs_started") or 0) > 0
    )

    summary = {
        "stamp": stamp,
        "wave": wave,
        "predecessor_stamp": predecessor,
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
            wave=wave,
            predecessor_stamp=predecessor,
            predecessor_package_relpath=predecessor_pkg_rel,
        )
        summary["package_integrity_ok"] = pkg_preview.get("package_integrity_ok")
        summary["package_semantics_ok"] = pkg_preview.get("package_semantics_ok")
        sem_preview = pkg_preview.get("package_semantic_validation") or {}
        code, reason = classify_runner_exit(
            dry_run=True,
            integrity_ok=integrity_ok,
            all_contract_registered=bool(sources.get("all_contract_registered")),
            package_integrity_ok=bool(pkg_preview.get("package_integrity_ok")),
            scientific_approved=scientific_approved,
            backlog_ok=backlog_ok,
            backlog_partial=backlog_partial,
            technical_semantics_ok=bool(sem_preview.get("technical_semantics_ok")),
        )
        summary["runner_exit_code"] = code
        summary["runner_exit_reason"] = reason
        print(json.dumps(summary, indent=2))
        return code

    outputs = {
        f"pdf_runtime_validation_{prefix}_{stamp}.json": ocr_report,
        f"institutional_recovery_diagnostics_{prefix}_{stamp}.json": recovery_diag,
        f"institutional_recovery_execution_{prefix}_{stamp}.json": recovery_exec,
        f"p7_backlog_execution_{prefix}_{stamp}.json": {
            "schema_version": "p7_backlog_execution_v1",
            "wave": wave,
            "stamp": stamp,
            "predecessor_stamp": predecessor,
            **backlog_summary,
        },
        f"source_contract_verification_{prefix}_{stamp}.json": sources,
        f"p6_benchmark_inventory_{prefix}_{stamp}.json": p6,
        f"p7_coverage_reconciliation_{prefix}_{stamp}.json": p7,
        f"per_source_final_audit_{prefix}_{stamp}.json": p9,
        f"pertinence_review_split_{prefix}_{stamp}.json": pertinence,
        f"post_2026_resume_runbook_{prefix}_{stamp}.json": runbook,
        f"exec_plan_compliance_matrix_{prefix}_{stamp}.json": compliance,
    }
    for name, payload in outputs.items():
        if name.startswith("benchmark_inventory") or name.startswith("global_coverage_matrix"):
            continue
        _atomic_write_json(_TRAIL / name, payload)

    package = build_candidate_delivery_package_b51(
        stamp=stamp,
        compliance=compliance,
        artifact_paths=artifact_paths,
        ev=ev,
        p6=p6,
        sources=sources,
        wave_local_keys=wave_local,
        wave=wave,
        predecessor_stamp=predecessor,
        predecessor_package_relpath=predecessor_pkg_rel,
    )
    _atomic_write_json(_TRAIL / f"candidate_delivery_package_{prefix}_{stamp}.json", package)

    md_matrix = compliance_matrix_markdown(compliance)
    (_TRAIL / f"exec_plan_compliance_matrix_{prefix}_{stamp}.md").write_text(
        md_matrix + "\n", encoding="utf-8"
    )
    (_TRAIL / f"candidate_delivery_package_{prefix}_{stamp}.md").write_text(
        delivery_package_markdown_b51(package) + "\n", encoding="utf-8"
    )

    date_slug = datetime.now(_TZ).strftime("%Y%m%d")
    harness_report = _formation_reports() / f"EXEC_PLAN_COMPLIANCE_{wave}_{date_slug}.md"
    harness_body = "\n".join(
        [
            f"# Matriz de conformidade exec.md — {wave}",
            "",
            f"**Stamp {wave}:** `{stamp}` · **Predecessor:** `{predecessor}`",
            f"**L2 HEAD (início runner):** `{head_before}`",
            f"**exec.md sha256:** `{exec_sha}`",
            "",
            md_matrix,
            "",
            f"## Gates {wave} (resumo)",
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
    sem_final = package.get("package_semantic_validation") or {}
    code, reason = classify_runner_exit(
        dry_run=False,
        integrity_ok=integrity_ok,
        all_contract_registered=bool(sources.get("all_contract_registered")),
        package_integrity_ok=bool(package.get("package_integrity_ok")),
        scientific_approved=scientific_approved,
        backlog_ok=backlog_ok,
        backlog_partial=backlog_partial,
        technical_semantics_ok=bool(sem_final.get("technical_semantics_ok")),
    )
    summary["runner_exit_code"] = code
    summary["runner_exit_reason"] = reason
    print(json.dumps(summary, indent=2))
    return code


if __name__ == "__main__":
    raise SystemExit(main())