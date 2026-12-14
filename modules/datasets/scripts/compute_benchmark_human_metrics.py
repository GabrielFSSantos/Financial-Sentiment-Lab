#!/usr/bin/env python3
"""Calcula métricas humanas agregadas a partir de importações privadas."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from modules.datasets.benchmark_human_stage import (
    build_frozen_automated_pertinence_predictions,
    compute_benchmark_human_metrics,
    load_automated_pertinence_labels,
    load_inventory,
    metrics_block_for_acceptance_gate,
)
from modules.scrapers import PROJECT_ROOT


def _resolve(path: Path) -> Path:
    return path if path.is_absolute() else PROJECT_ROOT / path


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--import-report", required=True, type=Path)
    parser.add_argument("--inventory", type=Path, default=None)
    parser.add_argument(
        "--predictions",
        type=Path,
        default=PROJECT_ROOT
        / "docs/research_trail/benchmark_automated_pertinence_predictions_b58_20261213_030404.json",
        help="Artefato L2 de predições congeladas (assess_annotation_focus)",
    )
    parser.add_argument("--stamp", default="20261213_030404")
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument(
        "--acceptance-gate-block",
        type=Path,
        default=None,
        help="Escreve bloco pronto para computed_acceptance_metrics (opcional)",
    )
    args = parser.parse_args()

    report = json.loads(args.import_report.read_text(encoding="utf-8"))
    records = report.get("records") or []
    doc_ids = [str(r.get("document_id")) for r in records if r.get("document_id")]
    inv = load_inventory(args.inventory)
    predictions_path = _resolve(args.predictions)
    if predictions_path.is_file():
        predictions = json.loads(predictions_path.read_text(encoding="utf-8"))
    else:
        predictions = build_frozen_automated_pertinence_predictions(
            inv, stamp=args.stamp, document_ids=sorted(set(doc_ids))
        )
    auto = load_automated_pertinence_labels(predictions, doc_ids)
    metrics = compute_benchmark_human_metrics(
        records,
        automated_labels=auto,
        inventory=inv,
        import_integrity_ok=report.get("import_integrity_ok"),
        metrics_evaluable=report.get("metrics_evaluable"),
        review_phase=report.get("review_phase"),
    )
    metrics["source"] = report.get("source") or (
        records[0].get("source") if records else None
    )
    metrics["benchmark_set"] = report.get("benchmark_set") or (
        records[0].get("benchmark_set") if records else None
    )
    metrics["import_integrity_ok"] = report.get("import_integrity_ok")
    metrics["human_review_complete"] = report.get("human_review_complete")
    metrics["predictions_artifact"] = str(predictions_path.relative_to(PROJECT_ROOT))
    metrics["predictions_fingerprint_sha256"] = predictions.get(
        "prediction_fingerprint_sha256"
    )
    metrics["automated_evaluability"] = {
        "evaluable": predictions.get("evaluable_count"),
        "inconclusive": predictions.get("inconclusive_count"),
        "document_count": predictions.get("document_count"),
    }

    out_path = _resolve(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(metrics, indent=2) + "\n", encoding="utf-8")
    if args.acceptance_gate_block and metrics.get("source"):
        gate_block = metrics_block_for_acceptance_gate(metrics)
        block_path = _resolve(args.acceptance_gate_block)
        block_path.parent.mkdir(parents=True, exist_ok=True)
        block_path.write_text(
            json.dumps(
                {str(metrics["source"]): gate_block},
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
    print(json.dumps(metrics, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())