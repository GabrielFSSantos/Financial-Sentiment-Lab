#!/usr/bin/env python3
"""Importa respostas editoriais dos instrumentos P6 (estado privado)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from modules.datasets.benchmark_human_stage import (
    _read_jsonl,
    benchmark_import_report_path,
    import_benchmark_human_responses,
)
from modules.scrapers import PROJECT_ROOT


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--responses", required=True, type=Path)
    parser.add_argument("--instrument-jsonl", required=True, type=Path)
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--expected-count", type=int, default=None)
    parser.add_argument("--stamp", default="20261213_030404")
    parser.add_argument("--source", default=None, help="Chave da fonte (path do relatório privado)")
    parser.add_argument("--benchmark-set", default=None, dest="benchmark_set")
    parser.add_argument("--reviewer", default=None)
    parser.add_argument(
        "--review-phase",
        default="final",
        choices=("final", "provisional"),
    )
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
        review_phase=args.review_phase,
    )
    out_path = args.out
    if out_path is None:
        source = args.source or report.get("source")
        benchmark_set = args.benchmark_set or report.get("benchmark_set")
        out_path = benchmark_import_report_path(
            stamp=args.stamp,
            source=str(source) if source else None,
            benchmark_set=str(benchmark_set) if benchmark_set else None,
            reviewer=args.reviewer,
        )
    if out_path.is_file():
        try:
            prior = json.loads(out_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            prior = None
        if (
            prior
            and prior.get("instrument_path") == report.get("instrument_path")
            and prior.get("source") == report.get("source")
            and prior.get("benchmark_set") == report.get("benchmark_set")
        ):
            merged = {str(r["document_id"]): r for r in prior.get("records") or []}
            for row in report.get("records") or []:
                merged[str(row["document_id"])] = row
            report["records"] = list(merged.values())
            inst_path = Path(str(report.get("instrument_path") or args.instrument_jsonl))
            if inst_path.is_file():
                expected_ids = {
                    str(t.get("document_id")) for t in _read_jsonl(inst_path) if t.get("document_id")
                }
                seen = {str(r.get("document_id")) for r in report["records"]}
                report["missing_documents"] = sorted(expected_ids - seen)
                report["human_review_complete"] = (
                    report.get("import_integrity_ok")
                    and not report["missing_documents"]
                    and all(
                        r.get("state") in {"complete", "abstained"} for r in report["records"]
                    )
                )
                phase = str(report.get("review_phase") or "final").lower()
                report["metrics_evaluable"] = (
                    report.get("import_integrity_ok")
                    and report["human_review_complete"]
                    and phase == "final"
                )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    if args.aggregate_trail:
        aggregate = {
            "schema_version": "benchmark_human_import_aggregate_v2",
            "source": report.get("source"),
            "benchmark_set": report.get("benchmark_set"),
            "review_phase": report.get("review_phase"),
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
                "metrics_evaluable": report.get("metrics_evaluable"),
                "import_integrity_ok": report.get("import_integrity_ok"),
            },
            indent=2,
        )
    )
    if not report.get("import_integrity_ok"):
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())