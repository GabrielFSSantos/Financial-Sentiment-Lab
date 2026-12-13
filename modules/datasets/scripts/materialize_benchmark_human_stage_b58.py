#!/usr/bin/env python3
"""Materializa seleções P6 e instrumentos privados B58-READY (sem texto no Git)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from modules.datasets.benchmark_human_stage import (
    build_per_source_development_selection,
    load_inventory,
    materialize_benchmark_dev_instruments,
    validate_pertinence_fillable_instrument,
)
from modules.datasets.scripts.run_scientific_consolidation_b42 import _formation_root
from modules.scrapers import PROJECT_ROOT


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--stamp", default="20261213_030404")
    parser.add_argument("--inventory", type=Path, default=None)
    parser.add_argument("--formation-reports", type=Path, default=None)
    parser.add_argument("--skip-dev-instruments", action="store_true")
    args = parser.parse_args()

    inv = load_inventory(args.inventory)
    selection = build_per_source_development_selection(inv, stamp=args.stamp)
    dev_manifest_path = (
        _formation_root()
        / "reports"
        / f"benchmark_dev_selection_manifest_private_b58ready_{args.stamp}.json"
    )
    if args.formation_reports:
        dev_manifest_path = args.formation_reports / dev_manifest_path.name
    dev_manifest_path.parent.mkdir(parents=True, exist_ok=True)
    dev_manifest_path.write_text(json.dumps(selection, indent=2) + "\n", encoding="utf-8")

    dev_inst_manifest = {"skipped": True}
    if not args.skip_dev_instruments:
        dev_inst_manifest = materialize_benchmark_dev_instruments(inv, selection)

    pertinence_jsonl = (
        Path.home()
        / ".local/state/financial-sentiment-lab/pertinence/pertinence_instrument_b46_20261210_153000.jsonl"
    )
    split = (
        PROJECT_ROOT
        / "docs/research_trail/pertinence_review_split_b58_20261213_030404.json"
    )
    pert_validation = validate_pertinence_fillable_instrument(
        instrument_jsonl=pertinence_jsonl, split_path=split
    )
    pointer = {
        "schema_version": "pertinence_fillable_instrument_pointer_v1",
        "wave": "B58-READY",
        "stamp": args.stamp,
        "fillable_instrument_path": str(pertinence_jsonl),
        "authorized_manifest_path": str(
            Path.home()
            / ".local/state/financial-sentiment-lab/pertinence/pertinence_instrument_manifest_b46_20261210_153000.json"
        ),
        "metadata_harness": "harness/stages/formation/reports/pertinence_review_instrument_private_b58final_20261212_190409.json",
        "split_l2": "docs/research_trail/pertinence_review_split_b58_20261213_030404.json",
        "validation": pert_validation,
        "validate_command": (
            "PYTHONPATH=. ./venv/bin/python -m modules.datasets.scripts."
            "validate_pertinence_fillable_instrument"
        ),
        "import_command": (
            "PYTHONPATH=. ./venv/bin/python -m modules.datasets.scripts."
            "import_pertinence_review_responses --responses PATH --out PATH"
        ),
    }
    pointer_path = dev_manifest_path.parent / (
        f"pertinence_fillable_instrument_pointer_b58ready_{args.stamp}.json"
    )
    pointer_path.write_text(json.dumps(pointer, indent=2) + "\n", encoding="utf-8")

    readiness = {
        "schema_version": "engineering_human_stage_readiness_v1",
        "wave": "B58-READY",
        "stamp": args.stamp,
        "engineering_ready_for_human_stage": bool(pert_validation.get("ok")),
        "human_validation_pending": True,
        "scientific_approval_pending": True,
        "future_temporal_completion_pending": True,
        "official_promotion": False,
        "pertinence_instrument_ok": pert_validation.get("ok"),
        "development_selection_manifest_private": dev_manifest_path.name,
        "development_instruments_private_manifest": dev_inst_manifest.get("manifest_path"),
        "mandatory_sources_in_selection": selection.get("mandatory_source_count"),
    }
    trail_path = (
        PROJECT_ROOT
        / f"docs/research_trail/engineering_human_stage_readiness_b58_{args.stamp}.json"
    )
    trail_path.write_text(json.dumps(readiness, indent=2) + "\n", encoding="utf-8")

    print(
        json.dumps(
            {
                "dev_manifest": str(dev_manifest_path),
                "pertinence_pointer": str(pointer_path),
                "readiness_trail": str(trail_path),
                "pertinence_ok": pert_validation.get("ok"),
            },
            indent=2,
        )
    )
    return 0 if pert_validation.get("ok") else 2


if __name__ == "__main__":
    raise SystemExit(main())