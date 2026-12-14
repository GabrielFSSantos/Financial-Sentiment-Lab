#!/usr/bin/env python3
"""Materializa instrumentos P6, aceitação e readiness B58-EXECUTION-READY."""

from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

from modules.datasets.benchmark_human_stage import (
    build_engineering_human_stage_readiness,
    build_per_source_development_selection,
    load_inventory,
    materialize_benchmark_acceptance_instruments,
    materialize_benchmark_dev_instruments,
    validate_materialized_instrument_file,
    validate_pertinence_fillable_instrument,
)
from modules.datasets.scripts.run_scientific_consolidation_b42 import _formation_root
from modules.scrapers import PROJECT_ROOT


def _ocr_functional() -> bool:
    return bool(shutil.which("tesseract")) and bool(shutil.which("pdftoppm"))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--stamp", default="20261213_030404")
    parser.add_argument("--inventory", type=Path, default=None)
    parser.add_argument("--formation-reports", type=Path, default=None)
    parser.add_argument("--skip-dev-instruments", action="store_true")
    parser.add_argument("--skip-acceptance-instruments", action="store_true")
    parser.add_argument("--reuse-selection-manifest", action="store_true")
    parser.add_argument("--force", action="store_true", help="Só com ausência de respostas humanas")
    args = parser.parse_args()

    inv = load_inventory(args.inventory)
    formation = _formation_root() / "reports"
    if args.formation_reports:
        formation = args.formation_reports

    dev_manifest_path = formation / (
        f"benchmark_dev_selection_manifest_private_b58ready_{args.stamp}.json"
    )
    if args.reuse_selection_manifest and dev_manifest_path.is_file():
        selection = json.loads(dev_manifest_path.read_text(encoding="utf-8"))
    else:
        selection = build_per_source_development_selection(inv, stamp=args.stamp)
        dev_manifest_path.parent.mkdir(parents=True, exist_ok=True)
        dev_manifest_path.write_text(json.dumps(selection, indent=2) + "\n", encoding="utf-8")

    dev_inst_manifest: dict = {"skipped": True}
    dev_validation_ok = True
    if not args.skip_dev_instruments:
        dev_inst_manifest = materialize_benchmark_dev_instruments(
            inv, selection, force=args.force
        )
        for block in selection.get("sources") or []:
            src = str(block.get("source") or "")
            ids = block.get("selected_document_ids") or []
            if not ids:
                continue
            path = (
                Path.home()
                / f".local/state/financial-sentiment-lab/benchmark_human/benchmark_dev_instrument_{src}_b58ready.jsonl"
            )
            val = validate_materialized_instrument_file(path=path, selected_ids=ids, source=src)
            if not val.get("human_instrument_ready"):
                dev_validation_ok = False

    acceptance_manifest: dict = {"skipped": True}
    acceptance_validation_ok = True
    if not args.skip_acceptance_instruments:
        acceptance_manifest = materialize_benchmark_acceptance_instruments(inv, force=args.force)
        root = Path.home() / ".local/state/financial-sentiment-lab/benchmark_human"
        cvm_path = root / "benchmark_acceptance_frozen_instrument_cvm_ipe_b58ready.jsonl"
        ex_path = root / "benchmark_retrospective_instrument_exame_b58ready.jsonl"
        cvm_ids = [
            str(d.get("id"))
            for d in json.loads(
                (PROJECT_ROOT / "docs/research_trail/benchmark_independent_freeze_cvm_20261210.json").read_text()
            ).get("documents")
            or []
            if d.get("id")
        ]
        exame_ids = sorted(
            {
                str(r.get("id"))
                for r in (inv.get("acceptance_candidates") or [])
                if r.get("source") == "exame"
                and r.get("exposure") == "retrospective_validation"
                and r.get("id")
            }
        )
        if cvm_path.is_file():
            cvm_val = validate_materialized_instrument_file(
                path=cvm_path, selected_ids=cvm_ids, source="cvm_ipe"
            )
            if not cvm_val.get("human_instrument_ready") or len(cvm_ids) != 30:
                acceptance_validation_ok = False
        if ex_path.is_file():
            ex_val = validate_materialized_instrument_file(
                path=ex_path, selected_ids=exame_ids, source="exame"
            )
            if not ex_val.get("human_instrument_ready") or len(exame_ids) != 53:
                acceptance_validation_ok = False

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
        "schema_version": "pertinence_fillable_instrument_pointer_v2",
        "wave": "B58-EXECUTION-READY",
        "stamp": args.stamp,
        "fillable_instrument_path": str(pertinence_jsonl),
        "split_l2": "docs/research_trail/pertinence_review_split_b58_20261213_030404.json",
        "validation": pert_validation,
        "validate_command": (
            "PYTHONPATH=. ./venv/bin/python -m modules.datasets.scripts."
            "validate_pertinence_fillable_instrument"
        ),
        "import_command": (
            "PYTHONPATH=. ./venv/bin/python -m modules.datasets.scripts."
            "import_pertinence_review_responses --responses PATH --out ~/.local/state/..."
        ),
    }
    pointer_path = formation / (
        f"pertinence_fillable_instrument_pointer_b58ready_{args.stamp}.json"
    )
    pointer_path.write_text(json.dumps(pointer, indent=2) + "\n", encoding="utf-8")

    predictions_trail = (
        PROJECT_ROOT
        / f"docs/research_trail/benchmark_automated_pertinence_predictions_b58_{args.stamp}.json"
    )
    predictions_ready = predictions_trail.is_file()
    readiness = build_engineering_human_stage_readiness(
        stamp=args.stamp,
        pertinence_validation=pert_validation,
        dev_manifest=dev_inst_manifest if not dev_inst_manifest.get("skipped") else None,
        acceptance_manifest=acceptance_manifest if not acceptance_manifest.get("skipped") else None,
        dev_validation_ok=dev_validation_ok,
        acceptance_validation_ok=acceptance_validation_ok,
        import_p6_ready=True,
        metrics_pipeline_ready=False,
        pertinence_metrics_pipeline_ready=True,
        editorial_metrics_pipeline_ready=True,
        critical_cases_pipeline_ready=True,
        automated_predictions_artifact_ready=predictions_ready,
        ocr_functional=_ocr_functional(),
    )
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
                "dev_validation_ok": dev_validation_ok,
                "acceptance_validation_ok": acceptance_validation_ok,
                "acceptance_manifest": acceptance_manifest.get("manifest_path"),
            },
            indent=2,
        )
    )
    ready = (
        pert_validation.get("ok")
        and dev_validation_ok
        and acceptance_validation_ok
    )
    return 0 if ready else 2


if __name__ == "__main__":
    raise SystemExit(main())