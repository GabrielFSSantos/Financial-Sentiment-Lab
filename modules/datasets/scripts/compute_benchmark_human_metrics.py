#!/usr/bin/env python3
"""Calcula métricas humanas agregadas a partir de importações privadas."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from modules.datasets.benchmark_human_stage import compute_benchmark_human_metrics
from modules.datasets.benchmark_human_stage import load_inventory
from modules.scrapers import PROJECT_ROOT


def _automated_pertinence_labels(inventory: dict, document_ids: list[str]) -> dict[str, bool | None]:
    rows = list(inventory.get("development") or []) + list(
        inventory.get("acceptance_candidates") or []
    )
    index = {str(r.get("id")): r for r in rows if r.get("id")}
    labels: dict[str, bool | None] = {}
    for doc_id in document_ids:
        row = index.get(doc_id) or {}
        state = str(row.get("pertinence_state") or "").lower()
        if state in {"eligible", "substantive", "substantiva"}:
            labels[doc_id] = True
        elif state in {"not_eligible", "rejected"}:
            labels[doc_id] = False
        else:
            labels[doc_id] = None
    return labels


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--import-report", required=True, type=Path)
    parser.add_argument("--inventory", type=Path, default=None)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()

    report = json.loads(args.import_report.read_text(encoding="utf-8"))
    records = report.get("records") or []
    doc_ids = [str(r.get("document_id")) for r in records if r.get("document_id")]
    inv = load_inventory(args.inventory)
    auto = _automated_pertinence_labels(inv, doc_ids)
    metrics = compute_benchmark_human_metrics(records, automated_labels=auto)
    metrics["source"] = records[0].get("source") if records else None
    metrics["benchmark_set"] = records[0].get("benchmark_set") if records else None
    metrics["import_integrity_ok"] = report.get("import_integrity_ok")
    metrics["human_review_complete"] = report.get("human_review_complete")

    out_path = args.out
    if not out_path.is_absolute():
        out_path = PROJECT_ROOT / out_path
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(metrics, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(metrics, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())