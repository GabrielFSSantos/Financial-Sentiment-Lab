"""Materializa inventário individual de benchmark (v2)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from modules.scrapers import PROJECT_ROOT
from modules.scrapers.benchmark.inventory import build_inventory


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--sources",
        default="configs/campaigns/sabesp_expansao_2026/benchmark/inventory_sources.yaml",
        type=Path,
    )
    parser.add_argument(
        "--exame-audit",
        default="docs/research_trail/exame_editorial_audit_20261209.json",
        type=Path,
    )
    parser.add_argument(
        "--previous",
        default="docs/research_trail/benchmark_inventory_individual_20261208.json",
        type=Path,
    )
    parser.add_argument(
        "--families",
        default="docs/research_trail/cvm_ri_document_families_20261209.json",
        type=Path,
    )
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()

    payload = build_inventory(
        sources_path=PROJECT_ROOT / args.sources,
        exame_audit_path=PROJECT_ROOT / args.exame_audit,
        previous_inventory_path=PROJECT_ROOT / args.previous if args.previous else None,
        family_registry_path=PROJECT_ROOT / args.families if args.families else None,
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(payload.get("counts", {}), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())