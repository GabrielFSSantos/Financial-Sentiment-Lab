#!/usr/bin/env python3
"""Materializa predições automatizadas de pertinência (artefato L2 congelado)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from modules.datasets.benchmark_human_stage import (
    build_frozen_automated_pertinence_predictions,
    build_per_source_development_selection,
    load_inventory,
)
from modules.scrapers import PROJECT_ROOT


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--stamp", default="20261213_030404")
    parser.add_argument("--inventory", type=Path, default=None)
    parser.add_argument(
        "--out",
        type=Path,
        default=PROJECT_ROOT
        / "docs/research_trail/benchmark_automated_pertinence_predictions_b58_20261213_030404.json",
    )
    parser.add_argument(
        "--scope",
        choices=("dev_selection", "full_inventory"),
        default="dev_selection",
    )
    args = parser.parse_args()

    inv = load_inventory(args.inventory)
    document_ids: list[str] | None = None
    if args.scope == "dev_selection":
        selection = build_per_source_development_selection(inv, stamp=args.stamp)
        document_ids = sorted(
            {
                str(doc_id)
                for block in selection.get("sources") or []
                for doc_id in (block.get("selected_document_ids") or [])
            }
        )
    artifact = build_frozen_automated_pertinence_predictions(
        inv, stamp=args.stamp, document_ids=document_ids
    )
    out = args.out if args.out.is_absolute() else PROJECT_ROOT / args.out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(artifact, indent=2) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "out": str(out),
                "document_count": artifact.get("document_count"),
                "evaluable_count": artifact.get("evaluable_count"),
                "inconclusive_count": artifact.get("inconclusive_count"),
                "fingerprint": artifact.get("prediction_fingerprint_sha256"),
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())