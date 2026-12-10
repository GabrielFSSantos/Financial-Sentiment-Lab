#!/usr/bin/env python3
"""Onda B.48 — correções B.47: integridade, P6/P7/P9/P10, runbook temporal."""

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
from modules.datasets.expansion_wave_b48 import (
    build_candidate_delivery_package_b48,
    build_p6_benchmark_inventory_b48,
    build_p7_coverage_reconciliation_b48,
    build_per_source_final_audit_b48,
    build_pertinence_202_split_b48,
    build_post_2026_resume_runbook_b48,
    delivery_package_markdown_b48,
    verify_source_contracts_b48,
)
from modules.datasets.pdf_runtime_validation import build_pdf_runtime_validation
from modules.scrapers import PROJECT_ROOT

_TRAIL = PROJECT_ROOT / "docs/research_trail"
_TZ = ZoneInfo("America/Sao_Paulo")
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
    args = parser.parse_args()
    stamp = args.date_stamp or _stamp_now()
    head_before = _l2_head_at_start()
    exec_sha, exec_path = _hash_exec_plan()

    ev = load_exec_plan_evidence()
    sources = verify_source_contracts_b48(ev)
    p6 = build_p6_benchmark_inventory_b48(ev)
    p7 = build_p7_coverage_reconciliation_b48(ev)
    p9 = build_per_source_final_audit_b48(ev, p7=p7)
    pertinence = build_pertinence_202_split_b48(ev)
    runbook = build_post_2026_resume_runbook_b48()
    ocr_report = build_pdf_runtime_validation(wave="B48", stamp=stamp)

    integrity_ok = bool((p6.get("integrity_gate") or {}).get("ok"))
    compliance = build_exec_plan_compliance_matrix(
        wave="B48",
        stamp=stamp,
        evidence=ev,
        exec_plan_sha256=exec_sha,
        sources_all_contract_pass=bool(sources.get("all_contract_registered")),
        p6_integrity_ok=integrity_ok,
    )

    artifact_paths = {
        "ledger": f"docs/research_trail/scientific_candidate_ledger_b43_20261210_090650.jsonl",
        "consolidation_input": (
            f"docs/research_trail/scientific_consolidation_input_manifest_b43_20261210_090650.json"
        ),
        "views_manifest": f"docs/research_trail/scientific_corpus_views_manifest_b43_20261210_090650.json",
        "duplicate_families": f"docs/research_trail/duplicate_group_evidence_b43_20261210_090650.json",
        "inventory_summary": f"docs/research_trail/full_recollection_inventory_summary_b39_20261210_001333.json",
        "coverage_matrix": f"docs/research_trail/global_coverage_matrix_b39_recoleta_20261210_001333.json",
        "freeze_readiness_b46": f"docs/research_trail/candidate_freeze_readiness_b46_20261210_153000.json",
        "acceptance_b46": f"docs/research_trail/b46_acceptance_results_20261210_153000.json",
        "compliance_matrix": f"docs/research_trail/exec_plan_compliance_matrix_b48_{stamp}.json",
        "source_contract_verification": f"docs/research_trail/source_contract_verification_b48_{stamp}.json",
        "p6_benchmark_inventory": f"docs/research_trail/p6_benchmark_inventory_b48_{stamp}.json",
        "p7_coverage_reconciliation": f"docs/research_trail/p7_coverage_reconciliation_b48_{stamp}.json",
        "per_source_audit": f"docs/research_trail/per_source_final_audit_b48_{stamp}.json",
        "pertinence_split": f"docs/research_trail/pertinence_review_split_b48_{stamp}.json",
        "post_2026_resume_runbook": f"docs/research_trail/post_2026_resume_runbook_b48_{stamp}.json",
        "pdf_runtime_validation": f"docs/research_trail/pdf_runtime_validation_b48_{stamp}.json",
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
        }
    )
    package = build_candidate_delivery_package_b48(
        stamp=stamp,
        compliance=compliance,
        artifact_paths=artifact_paths,
        ev=ev,
        wave_local_keys=wave_local,
    )

    summary = {
        "stamp": stamp,
        "l2_head_at_runner_start": head_before,
        "exec_plan_sha256": exec_sha,
        "exec_plan_path": exec_path,
        "status_counts": compliance.get("status_counts"),
        "delivery_threshold_met": compliance.get("original_plan_delivery_threshold_met"),
        "corpus_integrity_ok": (compliance.get("corpus_integrity") or {}).get("integrity_ok"),
        "sources_contract_14": sources.get("all_contract_registered"),
        "p6_integrity_ok": integrity_ok,
        "p6_scientific_approved": (p6.get("scientific_gate") or {}).get("approved"),
        "p7_directed_cells": p7.get("directed_cell_count"),
        "p7_not_executed": p7.get("not_executed_count"),
        "package_integrity_ok": package.get("package_integrity_ok"),
        "ocr_runtime_functional": ocr_report.get("ocr_runtime_functional"),
    }

    if args.dry_run:
        print(json.dumps(summary, indent=2))
        return 0

    outputs = {
        f"source_contract_verification_b48_{stamp}.json": sources,
        f"p6_benchmark_inventory_b48_{stamp}.json": p6,
        f"p7_coverage_reconciliation_b48_{stamp}.json": p7,
        f"per_source_final_audit_b48_{stamp}.json": p9,
        f"pertinence_review_split_b48_{stamp}.json": pertinence,
        f"post_2026_resume_runbook_b48_{stamp}.json": runbook,
        f"pdf_runtime_validation_b48_{stamp}.json": ocr_report,
        f"exec_plan_compliance_matrix_b48_{stamp}.json": compliance,
        f"candidate_delivery_package_b48_{stamp}.json": package,
    }
    for name, payload in outputs.items():
        _write_json(_TRAIL / name, payload)

    md_matrix = compliance_matrix_markdown(compliance)
    (_TRAIL / f"exec_plan_compliance_matrix_b48_{stamp}.md").write_text(md_matrix + "\n", encoding="utf-8")
    (_TRAIL / f"candidate_delivery_package_b48_{stamp}.md").write_text(
        delivery_package_markdown_b48(package) + "\n", encoding="utf-8"
    )

    date_slug = datetime.now(_TZ).strftime("%Y%m%d")
    harness_report = _formation_reports() / f"EXEC_PLAN_COMPLIANCE_B48_{date_slug}.md"
    harness_body = "\n".join(
        [
            "# Matriz de conformidade exec.md — B.48",
            "",
            f"**Stamp B.48:** `{stamp}` · **Baseline B.47:** `20261210_161030`",
            f"**L2 HEAD (início runner):** `{head_before}`",
            f"**exec.md sha256:** `{exec_sha}`",
            "",
            "_SHAs pós-push: registrar no `ONDA_B48_RELATORIO_COORDENADOR` após `git push` "
            "(evita commit circular com HEAD).",
            "",
            md_matrix,
            "",
            "## Gates B.48 (resumo)",
            "",
            f"- Contratos fonte 14/14: **{sources.get('sources_contract_registered')}/14**",
            f"- P6 integridade: **{integrity_ok}** · científico approved global: **{(p6.get('scientific_gate') or {}).get('approved')}**",
            f"- P7 células direcionadas: **{p7.get('directed_cell_count')}** · not_executed: **{p7.get('not_executed_count')}**",
            f"- Pacote íntegro: **{package.get('package_integrity_ok')}**",
            f"- OCR runtime: **{ocr_report.get('ocr_runtime_functional')}**",
        ]
    )
    harness_report.write_text(harness_body + "\n", encoding="utf-8")

    print(json.dumps({"stamp": stamp, "outputs": list(outputs), **summary}, indent=2))
    return 0 if sources.get("all_contract_registered") and package.get("package_integrity_ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())