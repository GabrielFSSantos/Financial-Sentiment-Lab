#!/usr/bin/env python3
"""Importa e valida respostas do instrumento de pertinência humana."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from modules.datasets.benchmark_human_stage import import_pertinence_review_responses
from modules.scrapers import PROJECT_ROOT


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--responses", required=True, type=Path)
    parser.add_argument(
        "--instrument-jsonl",
        type=Path,
        default=Path.home()
        / ".local/state/financial-sentiment-lab/pertinence/pertinence_instrument_b46_20261210_153000.jsonl",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=Path.home()
        / ".local/state/financial-sentiment-lab/pertinence/pertinence_import_report_private.json",
    )
    parser.add_argument(
        "--aggregate-trail",
        type=Path,
        default=None,
        help="Opcional: resumo sem justificativas em docs/research_trail",
    )
    args = parser.parse_args()

    payload = json.loads(args.responses.read_text(encoding="utf-8"))
    rows = payload.get("responses") if isinstance(payload, dict) else payload
    if not isinstance(rows, list):
        raise SystemExit("responses deve ser lista ou objeto com chave responses")

    report = import_pertinence_review_responses(rows, instrument_jsonl=args.instrument_jsonl)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    out_path = args.out
    if not out_path.is_absolute():
        out_path = PROJECT_ROOT / out_path
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    if args.aggregate_trail:
        aggregate = {
            "schema_version": "pertinence_import_aggregate_v1",
            "import_integrity_ok": report.get("import_integrity_ok"),
            "expected_documents": report.get("expected_documents"),
            "valid_documents": report.get("valid_documents"),
            "completed_documents": report.get("completed_documents"),
            "human_review_complete": report.get("human_review_complete"),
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
                "ok": report.get("import_integrity_ok"),
                "validated": report.get("n_validated"),
                "human_review_complete": report.get("human_review_complete"),
                "private_report": str(out_path),
            },
            indent=2,
        )
    )
    return 0 if report.get("import_integrity_ok") else 2


if __name__ == "__main__":
    raise SystemExit(main())