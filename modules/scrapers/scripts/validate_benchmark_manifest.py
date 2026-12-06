"""Valida manifesto do benchmark — gate de integridade e gate científico."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import yaml

from modules.scrapers import PROJECT_ROOT
from modules.scrapers.benchmark.manifest_gates import run_integrity_gate, run_scientific_gate


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--manifest",
        default="configs/campaigns/sabesp_expansao_2026/benchmark/acceptance_manifest.yaml",
        type=Path,
    )
    parser.add_argument("--inventory", required=True, type=Path)
    parser.add_argument("--scientific-only", action="store_true")
    parser.add_argument("--integrity-only", action="store_true")
    args = parser.parse_args()

    manifest_path = args.manifest
    inv = json.loads((PROJECT_ROOT / args.inventory).read_text(encoding="utf-8"))
    manifest = yaml.safe_load((PROJECT_ROOT / manifest_path).read_text(encoding="utf-8"))

    integrity = run_integrity_gate(
        manifest_path=manifest_path.as_posix(),
        inventory=inv,
    )
    scientific = run_scientific_gate(
        manifest=manifest,
        inventory=inv,
        integrity_ok=bool(integrity["ok"]),
    )

    payload = {
        "integrity": integrity,
        "scientific": scientific,
        "ok_integrity": integrity["ok"],
        "ok_scientific": scientific["ok"],
        "approved_scientific": scientific["approved"],
    }
    print(json.dumps(payload, indent=2, ensure_ascii=False))

    if args.scientific_only:
        return 0 if scientific["approved"] else 1
    if args.integrity_only:
        return 0 if integrity["ok"] else 1
    return 0 if integrity["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())