"""Valida consistência entre acceptance_manifest.yaml e inventário."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import yaml

from modules.scrapers import PROJECT_ROOT


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--manifest",
        default="configs/campaigns/sabesp_expansao_2026/benchmark/acceptance_manifest.yaml",
        type=Path,
    )
    parser.add_argument("--inventory", required=True, type=Path)
    args = parser.parse_args()

    manifest = yaml.safe_load((PROJECT_ROOT / args.manifest).read_text(encoding="utf-8"))
    inv = json.loads((PROJECT_ROOT / args.inventory).read_text(encoding="utf-8"))
    counts = inv.get("counts") or {}
    dev_by_src = counts.get("development_by_source") or {}

    errors: list[str] = []
    for key, block in (manifest.get("development_sets") or {}).items():
        claimed = int(block.get("n_available") or 0)
        actual = int(dev_by_src.get(key, 0))
        if key in dev_by_src and claimed != actual:
            errors.append(f"development_sets.{key}: manifest={claimed} inventory={actual}")

    exame_acc = int(counts.get("acceptance_candidates") or 0)
    acc_block = (manifest.get("acceptance_sets") or {}).get("exame")
    if acc_block is not None:
        if int(acc_block.get("n_available") or 0) != exame_acc:
            errors.append(
                f"acceptance_sets.exame: manifest={acc_block.get('n_available')} inventory={exame_acc}"
            )
    elif exame_acc > 0:
        errors.append("acceptance_sets.exame ausente no manifesto")

    payload = {
        "ok": not errors,
        "errors": errors,
        "inventory_counts": counts,
    }
    print(json.dumps(payload, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())