#!/usr/bin/env python3
"""Fila documental CVM/RI reconciliada — evidências e fila acionável."""

from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from modules.scrapers import PROJECT_ROOT
from modules.scrapers.recollection.institutional_recovery_queue import (
    build_institutional_recovery_payload,
)


def _run_ids_from_matrix(matrix: dict[str, Any]) -> set[str]:
    """Runs de fontes institucionais com células abertas — referência, não filtro documental."""
    run_ids: set[str] = set()
    for cell in matrix.get("cells") or []:
        if str(cell.get("source") or "") not in {"cvm_ipe", "sabesp_ri"}:
            continue
        rid = str(cell.get("preferred_run_id") or cell.get("last_run_id") or "").strip()
        if rid:
            run_ids.add(rid)
    return run_ids


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--matrix-json",
        type=Path,
        default=PROJECT_ROOT
        / "docs/research_trail/global_coverage_matrix_b36_recoleta_20261209_204835.json",
    )
    parser.add_argument(
        "--prior-queue-json",
        type=Path,
        default=PROJECT_ROOT / "docs/research_trail/institutional_document_recovery_queue_b38_20261209.json",
    )
    parser.add_argument(
        "--prior-b36-queue-json",
        type=Path,
        default=PROJECT_ROOT / "docs/research_trail/institutional_document_recovery_queue_b36_20261209.json",
    )
    parser.add_argument("--wave", default="B39")
    parser.add_argument("--all-sidecars", action="store_true", help="Todos os sidecars (default).")
    parser.add_argument("--json-out", type=Path, default=None)
    args = parser.parse_args()

    matrix = json.loads(args.matrix_json.read_text(encoding="utf-8"))
    prior_count = None
    prior_wave_stats: dict[str, Any] = {}
    if args.prior_queue_json.is_file():
        prior = json.loads(args.prior_queue_json.read_text(encoding="utf-8"))
        recon_b37 = prior.get("reconciliation") or {}
        prior_count = int(recon_b37.get("prior_b36_evidence_entries") or prior.get("document_count") or 0)
        prior_wave_stats["B37"] = recon_b37 or prior
    if args.prior_b36_queue_json.is_file():
        prior36 = json.loads(args.prior_b36_queue_json.read_text(encoding="utf-8"))
        prior_wave_stats["B36"] = prior36.get("reconciliation") or prior36

    run_ids = None if args.all_sidecars else _run_ids_from_matrix(matrix) or None
    payload = build_institutional_recovery_payload(
        run_ids=run_ids,
        prior_evidence_count=prior_count,
        prior_wave_stats=prior_wave_stats or None,
    )
    stamp = datetime.now(ZoneInfo("America/Sao_Paulo")).strftime("%Y%m%d")
    wave_slug = str(args.wave).lower().replace(".", "")
    out = args.json_out or (
        PROJECT_ROOT / f"docs/research_trail/institutional_document_recovery_queue_{wave_slug}_{stamp}.json"
    )
    payload["wave"] = args.wave
    payload["generated_at"] = datetime.now(ZoneInfo("America/Sao_Paulo")).isoformat()
    payload["matrix_source"] = args.matrix_json.relative_to(PROJECT_ROOT).as_posix()
    payload["prior_queue_source"] = (
        args.prior_queue_json.relative_to(PROJECT_ROOT).as_posix()
        if args.prior_queue_json.is_file()
        else None
    )

    out.parent.mkdir(parents=True, exist_ok=True)
    if out.exists() and out.stat().st_size > 0:
        raise SystemExit(f"refusing to overwrite: {out}")
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    recon = payload.get("reconciliation") or {}
    print(
        json.dumps(
            {
                "out": str(out),
                "evidence": recon.get("evidence_observations"),
                "identities": recon.get("identities_reconciled"),
                "actionable": recon.get("actionable_queue_count"),
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())