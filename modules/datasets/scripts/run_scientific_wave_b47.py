#!/usr/bin/env python3
"""Onda B.47 — matriz exec.md, verificação 14 fontes, P6/P7/P9/P10 (sem promoção)."""

from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from modules.datasets.exec_plan_compliance import (
    build_exec_plan_compliance_matrix,
    compliance_matrix_markdown,
)
from modules.datasets.exec_plan_evidence import load_exec_plan_evidence
from modules.datasets.expansion_wave_b47 import (
    build_candidate_delivery_package,
    build_p6_acceptance_demonstration,
    build_p7_directed_recollection_audit,
    build_per_source_final_audit,
    delivery_package_markdown,
    verify_source_contracts,
)
from modules.scrapers import PROJECT_ROOT

_TRAIL = PROJECT_ROOT / "docs/research_trail"
_TZ = ZoneInfo("America/Sao_Paulo")


def _stamp_now() -> str:
    return datetime.now(_TZ).strftime("%Y%m%d_%H%M%S")


def _formation_reports() -> Path:
    env = Path(__file__).resolve().parents[4]
    harness_reports = env / "harness/stages/formation/reports"
    if harness_reports.is_dir():
        return harness_reports
    alt = Path.home() / "GitHub/Workspaces/projects/financial-sentiment-lab/harness/stages/formation/reports"
    return alt if alt.is_dir() else _TRAIL


def _write_json(path: Path, payload: Any) -> None:
    if path.exists():
        raise SystemExit(f"refusing to overwrite: {path}")
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--date-stamp", default=None)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    stamp = args.date_stamp or _stamp_now()

    ev = load_exec_plan_evidence()
    compliance = build_exec_plan_compliance_matrix(wave="B47", stamp=stamp, evidence=ev)
    sources = verify_source_contracts(ev)
    p6 = build_p6_acceptance_demonstration(ev)
    p7 = build_p7_directed_recollection_audit(ev)
    p9 = build_per_source_final_audit(ev)
    package = build_candidate_delivery_package(stamp=stamp, compliance=compliance, ev=ev)

    summary = {
        "stamp": stamp,
        "l2_head": compliance.get("l2_head"),
        "status_counts": compliance.get("status_counts"),
        "delivery_threshold_met": compliance.get("original_plan_delivery_threshold_met"),
        "sources_14_pass": sources.get("all_pass"),
        "p6_integrity_ok": (p6.get("integrity_gate") or {}).get("ok"),
        "directed_cells": p7.get("directed_cell_count"),
        "per_source_audits": p9.get("sources_audited"),
    }

    if args.dry_run:
        print(json.dumps(summary, indent=2))
        return 0

    outputs = {
        f"exec_plan_compliance_matrix_b47_{stamp}.json": compliance,
        f"source_contract_verification_b47_{stamp}.json": sources,
        f"p6_acceptance_demonstration_b47_{stamp}.json": p6,
        f"p7_directed_recollection_audit_b47_{stamp}.json": p7,
        f"per_source_final_audit_b47_{stamp}.json": p9,
        f"candidate_delivery_package_b47_{stamp}.json": package,
    }
    for name, payload in outputs.items():
        _write_json(_TRAIL / name, payload)

    md_matrix = compliance_matrix_markdown(compliance)
    (_TRAIL / f"exec_plan_compliance_matrix_b47_{stamp}.md").write_text(md_matrix + "\n", encoding="utf-8")
    (_TRAIL / f"candidate_delivery_package_b47_{stamp}.md").write_text(
        delivery_package_markdown(package) + "\n", encoding="utf-8"
    )

    date_slug = datetime.now(_TZ).strftime("%Y%m%d")
    harness_report = _formation_reports() / f"EXEC_PLAN_COMPLIANCE_B47_{date_slug}.md"
    harness_body = "\n".join(
        [
            "# Matriz de conformidade exec.md — B.47",
            "",
            f"**Stamp B.47:** `{stamp}` · **Baseline B.46:** `20261210_153000`",
            "",
            md_matrix,
            "",
            "## Gates B.47 (resumo)",
            "",
            f"- Fontes 14/14 contrato: **{sources.get('sources_passing')}/14**",
            f"- P6 integridade manifesto: **{(p6.get('integrity_gate') or {}).get('ok')}**",
            f"- Células direcionadas P7: **{p7.get('directed_cell_count')}**",
            f"- Auditorias P9: **{p9.get('sources_audited')}** fontes",
            "",
            f"L2 HEAD: `{compliance.get('l2_head')}`",
        ]
    )
    if harness_report.exists():
        harness_report.write_text(harness_report.read_text(encoding="utf-8") + "\n---\n\n" + harness_body, encoding="utf-8")
    else:
        harness_report.write_text(harness_body + "\n", encoding="utf-8")

    print(json.dumps({"stamp": stamp, "outputs": list(outputs), **summary}, indent=2))
    return 0 if sources.get("all_pass") else 1


if __name__ == "__main__":
    raise SystemExit(main())