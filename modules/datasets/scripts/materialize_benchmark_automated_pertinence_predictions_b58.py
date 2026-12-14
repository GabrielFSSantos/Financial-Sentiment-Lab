#!/usr/bin/env python3
"""Materializa predições automatizadas de pertinência (artefato L2 congelado)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from modules.datasets.benchmark_human_stage import (
    acceptance_automated_prediction_document_ids,
    build_frozen_automated_pertinence_predictions,
    build_per_source_development_selection,
    DEFAULT_ACCEPTANCE_PREDICTIONS_COMPLEMENT,
    DEFAULT_DEV_PREDICTIONS_ARTIFACT,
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
        default=None,
        help="Destino; default depende do --scope",
    )
    parser.add_argument(
        "--scope",
        choices=("dev_selection", "acceptance_complement", "full_inventory"),
        default="dev_selection",
    )
    args = parser.parse_args()

    inv = load_inventory(args.inventory)
    document_ids: list[str] | None = None
    default_out = DEFAULT_DEV_PREDICTIONS_ARTIFACT
    if args.scope == "dev_selection":
        selection = build_per_source_development_selection(inv, stamp=args.stamp)
        document_ids = sorted(
            {
                str(doc_id)
                for block in selection.get("sources") or []
                for doc_id in (block.get("selected_document_ids") or [])
            }
        )
    elif args.scope == "acceptance_complement":
        document_ids = acceptance_automated_prediction_document_ids(inv)
        default_out = DEFAULT_ACCEPTANCE_PREDICTIONS_COMPLEMENT
    artifact = build_frozen_automated_pertinence_predictions(
        inv, stamp=args.stamp, document_ids=document_ids
    )
    if args.scope == "acceptance_complement":
        artifact["scope"] = "acceptance_cvm_exame_complement"
        artifact["complements_dev_artifact"] = str(
            DEFAULT_DEV_PREDICTIONS_ARTIFACT.relative_to(PROJECT_ROOT)
        )
        artifact["task_coverage_note"] = "308 dev + 30 CVM + 53 Exame = 391 tarefas"
    out_path = args.out or default_out
    out = out_path if out_path.is_absolute() else PROJECT_ROOT / out_path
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