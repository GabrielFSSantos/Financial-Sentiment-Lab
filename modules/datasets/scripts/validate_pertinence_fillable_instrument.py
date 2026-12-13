#!/usr/bin/env python3
"""Valida instrumento preenchível da fila pertinência (202 itens)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from modules.datasets.benchmark_human_stage import validate_pertinence_fillable_instrument
from modules.scrapers import PROJECT_ROOT


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--instrument-jsonl",
        type=Path,
        default=Path.home()
        / ".local/state/financial-sentiment-lab/pertinence/pertinence_instrument_b46_20261210_153000.jsonl",
    )
    parser.add_argument(
        "--split",
        type=Path,
        default=PROJECT_ROOT
        / "docs/research_trail/pertinence_review_split_b58_20261213_030404.json",
    )
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--expected-count", type=int, default=202)
    args = parser.parse_args()

    report = validate_pertinence_fillable_instrument(
        instrument_jsonl=args.instrument_jsonl,
        split_path=args.split,
        expected_count=args.expected_count,
    )
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if report.get("ok") else 2


if __name__ == "__main__":
    raise SystemExit(main())