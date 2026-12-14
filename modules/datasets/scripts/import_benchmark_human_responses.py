#!/usr/bin/env python3
"""Importa respostas editoriais dos instrumentos P6 (estado privado)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from modules.datasets.benchmark_human_stage import import_benchmark_human_responses
from modules.scrapers import PROJECT_ROOT


def _default_private_out(stamp: str) -> Path:
    return (
        Path.home()
        / f".local/state/financial-sentiment-lab/benchmark_human/import_report_b58_{stamp}.json"
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--responses", required=True, type=Path)
    parser.add_argument("--instrument-jsonl", required=True, type=Path)
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--expected-count", type=int, default=None)
    parser.add_argument("--stamp", default="20261213_030404")
    parser.add_argument(
        "--aggregate-trail",
        type=Path,
        default=None,
        help="Relatório agregado não sensível (sem justificativas)",
    )
    args = parser.parse_args()

    payload = json.loads(args.responses.read_text(encoding="utf-8"))
    rows = payload.get("responses") if isinstance(payload, dict) else payload
    if not isinstance(rows, list):
        raise SystemExit("responses deve ser lista ou objeto com chave responses")

    report = import_benchmark_human_responses(
        rows,
        instrument_jsonl=args.instrument_jsonl,
        expected_documents=args.expected_count,
    )
    out_path = args.out or _default_private_out(args.stamp)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    if args.aggregate_trail:
        aggregate = {
            "schema_version": "benchmark_human_import_aggregate_v1",
            "instrument_path": report.get("instrument_path"),
            "import_integrity_ok": report.get("import_integrity_ok"),
            "expected_documents": report.get("expected_documents"),
            "valid_documents": report.get("valid_documents"),
            "completed_documents": report.get("completed_documents"),
            "abstained_documents": report.get("abstained_documents"),
            "missing_documents_count": len(report.get("missing_documents") or []),
            "human_review_complete": report.get("human_review_complete"),
            "metrics_evaluable": report.get("metrics_evaluable"),
            "private_detail_path": str(out_path),
        }
        trail = args.aggregate_trail
        if not trail.is_absolute():
            trail = PROJECT_ROOT / trail
        trail.parent.mkdir(parents=True, exist_ok=True)
        trail.write_text(json.dumps(aggregate, indent=2) + "\n", encoding="utf-8")

    print(
        json.dumps(
            {
                "ok": report.get("ok"),
                "private_report": str(out_path),
                "human_review_complete": report.get("human_review_complete"),
            },
            indent=2,
        )
    )
    return 0 if report.get("import_integrity_ok") else 2


if __name__ == "__main__":
    raise SystemExit(main())