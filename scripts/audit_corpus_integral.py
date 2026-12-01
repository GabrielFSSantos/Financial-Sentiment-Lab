#!/usr/bin/env python3
"""Auditoria integral do corpus strict Sabesp."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from modules.datasets.corpus_integral_audit import run_integral_audit

STRICT = ROOT / "data/water_utilities_corpus/articles_strict_sabesp.csv"


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--csv", type=Path, default=STRICT)
    p.add_argument("--triagem", type=Path, default=None)
    p.add_argument(
        "--output-dir",
        type=Path,
        default=ROOT / "outputs/corpus_inventory/corpus_integral_20261201",
    )
    args = p.parse_args()
    paths = run_integral_audit(args.csv, triagem_csv=args.triagem, output_dir=args.output_dir)
    print(json.dumps({k: str(v) for k, v in paths.items()}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())