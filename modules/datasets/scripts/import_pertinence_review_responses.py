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
    parser.add_argument("--out", required=True, type=Path)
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
    print(json.dumps({"ok": report.get("ok"), "validated": report.get("n_validated")}, indent=2))
    return 0 if report.get("ok") else 2


if __name__ == "__main__":
    raise SystemExit(main())