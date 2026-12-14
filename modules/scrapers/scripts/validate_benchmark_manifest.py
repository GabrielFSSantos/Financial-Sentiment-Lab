"""Valida manifesto do benchmark — gate de integridade e gate científico."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import yaml

from modules.scrapers import PROJECT_ROOT
from modules.datasets.benchmark_human_stage import (
    merge_computed_acceptance_metrics,
    validate_computed_metrics_overlay,
)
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
    parser.add_argument(
        "--computed-metrics-overlay",
        type=Path,
        default=None,
        help="JSON {source_key: metrics_block} — overlay in-memory, não altera o YAML",
    )
    args = parser.parse_args()

    manifest_path = args.manifest
    inv_path = args.inventory
    if not inv_path.is_absolute():
        inv_path = PROJECT_ROOT / inv_path
    inv = json.loads(inv_path.read_text(encoding="utf-8"))
    manifest = yaml.safe_load((PROJECT_ROOT / manifest_path).read_text(encoding="utf-8"))
    overlay_errors: list[str] = []
    if args.computed_metrics_overlay:
        overlay_path = args.computed_metrics_overlay
        if not overlay_path.is_absolute():
            overlay_path = PROJECT_ROOT / overlay_path
        overlay = json.loads(overlay_path.read_text(encoding="utf-8"))
        overlay_errors = validate_computed_metrics_overlay(overlay, manifest)
        if overlay_errors:
            integrity = {
                "gate": "integrity",
                "ok": False,
                "state": "invalid_overlay",
                "errors": overlay_errors,
            }
            scientific = run_scientific_gate(
                manifest=manifest,
                inventory=inv,
                integrity_ok=False,
            )
            payload = {
                "integrity": integrity,
                "scientific": scientific,
                "ok_integrity": False,
                "ok_scientific": False,
                "approved_scientific": False,
                "overlay_errors": overlay_errors,
            }
            print(json.dumps(payload, indent=2, ensure_ascii=False))
            return 1
        manifest = merge_computed_acceptance_metrics(manifest, overlay, strict=True)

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