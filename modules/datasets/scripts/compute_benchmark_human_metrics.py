#!/usr/bin/env python3
"""Calcula métricas humanas agregadas a partir de importações privadas."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from modules.datasets.benchmark_human_stage import (
    DEFAULT_ACCEPTANCE_PREDICTIONS_COMPLEMENT,
    DEFAULT_DEV_PREDICTIONS_ARTIFACT,
    compute_benchmark_human_metrics,
    load_inventory,
    metrics_block_for_acceptance_gate,
    resolve_automated_pertinence_predictions,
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
        default=DEFAULT_DEV_PREDICTIONS_ARTIFACT,
        help="Artefato L2 dev (308) — assess_annotation_focus congelado",
    )
    parser.add_argument(
        "--predictions-complement",
        type=Path,
        default=DEFAULT_ACCEPTANCE_PREDICTIONS_COMPLEMENT,
        help="Complemento CVM+Exame (83) — não sobrescreve o artefato dev",
    )
    parser.add_argument("--stamp", default="20261213_030404")
    parser.add_argument(
        "--allow-on-the-fly-predictions",
        action="store_true",
        help="Permite regenerar predições ausentes (não usar no caminho científico final)",
    )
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
    predictions, resolution = resolve_automated_pertinence_predictions(
        doc_ids,
        dev_artifact_path=_resolve(args.predictions),
        complement_artifact_path=_resolve(args.predictions_complement),
        inventory=inv,
        stamp=args.stamp,
        allow_on_the_fly=args.allow_on_the_fly_predictions,
    )
    if not resolution.get("frozen_complete") and not args.allow_on_the_fly_predictions:
        limitations = resolution.get("limitations") or []
        metrics = {
            "schema_version": "benchmark_human_metrics_v2",
            "source": report.get("source"),
            "benchmark_set": report.get("benchmark_set"),
            "review_phase": report.get("review_phase"),
            "import_integrity_ok": report.get("import_integrity_ok"),
            "metrics_evaluable": False,
            "approved_for_gate": False,
            "automated_predictions_resolution": resolution,
            "limitations": limitations,
            "pertinence_precision": "not_evaluable",
            "pertinence_recall": "not_evaluable",
            "pertinence_f1": "not_evaluable",
            "editorial_precision": "not_evaluable",
            "editorial_recall": "not_evaluable",
            "editorial_f1": "not_evaluable",
            "editorial_token_pr_status": "methodological_pending",
        }
        out_path = _resolve(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(metrics, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(metrics, indent=2))
        return 3

    auto = {
        str(r["document_id"]): r.get("automated_pertinence_eligible")
        for r in predictions.get("records") or []
        if r.get("document_id")
    }
    metrics = compute_benchmark_human_metrics(
        records,
        automated_labels=auto,
        inventory=inv,
        import_integrity_ok=report.get("import_integrity_ok"),
        metrics_evaluable=report.get("metrics_evaluable"),
        review_phase=report.get("review_phase"),
    )
    metrics["source"] = report.get("source") or metrics.get("source")
    metrics["benchmark_set"] = report.get("benchmark_set") or metrics.get("benchmark_set")
    metrics["import_integrity_ok"] = report.get("import_integrity_ok")
    metrics["human_review_complete"] = report.get("human_review_complete")
    metrics["predictions_artifact"] = str(_resolve(args.predictions).relative_to(PROJECT_ROOT))
    metrics["predictions_complement_artifact"] = str(
        _resolve(args.predictions_complement).relative_to(PROJECT_ROOT)
    )
    metrics["predictions_fingerprint_sha256"] = predictions.get("prediction_fingerprint_sha256")
    metrics["automated_predictions_resolution"] = resolution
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