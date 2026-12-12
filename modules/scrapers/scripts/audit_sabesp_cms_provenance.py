#!/usr/bin/env python3
"""Auditoria de proveniência Sabesp CMS (bytes/sidecars) sem recoleta em massa."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from modules.scrapers import PROJECT_ROOT
from modules.scrapers.benchmark.cvm_sidecar_evidence import load_site_sidecar_index
from modules.scrapers.recollection.inventory import resolve_run_csv, read_csv

_DEFAULT_INV = (
    PROJECT_ROOT / "docs/research_trail/benchmark_inventory_individual_b58_20261212_121816.json"
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json-out", type=Path, required=True)
    parser.add_argument("--inventory-json", type=Path, default=_DEFAULT_INV)
    args = parser.parse_args()

    inv = json.loads(args.inventory_json.read_text(encoding="utf-8"))
    dev = [r for r in inv.get("development") or [] if r.get("source") == "sabesp_noticias"]
    with_sha = sum(1 for r in dev if r.get("raw_sha256"))
    sidecar_index = load_site_sidecar_index(
        campaign_id="sabesp_expansao_2026",
        site_key="sabesp_noticias",
        run_ids=None,
    )
    indexed_with_raw = sum(
        1
        for entries in sidecar_index.values()
        for e in entries
        if str(e.get("raw_sha256") or "").strip()
    )
    cache_root = PROJECT_ROOT / "outputs/campaigns/sabesp_expansao_2026/cache/sabesp_noticias"
    cache_files = list(cache_root.rglob("*")) if cache_root.is_dir() else []
    cache_bytes_files = [p for p in cache_files if p.is_file() and not p.name.endswith(".json")]

    pilot_run = "pilot_sabesp_cms_api_b58_202205"
    pilot_rows = 0
    pilot_path = resolve_run_csv(
        campaign_id="sabesp_expansao_2026", run_id=pilot_run, source="sabesp_noticias"
    )
    if pilot_path.is_file():
        pilot_rows = len(read_csv(pilot_path))

    payload = {
        "schema_version": "sabesp_cms_provenance_audit_v1",
        "sabesp_noticias_development_rows": len(dev),
        "inventory_raw_sha256_populated": with_sha,
        "sidecar_records_indexed": sum(len(v) for v in sidecar_index.values()),
        "sidecar_with_raw_sha256": indexed_with_raw,
        "cache_files_under_sabesp_noticias": len(cache_bytes_files),
        "pilot_run_id": pilot_run,
        "pilot_csv_rows": pilot_rows,
        "documents_without_original_capture_estimate": max(0, len(dev) - with_sha),
    }
    args.json_out.parent.mkdir(parents=True, exist_ok=True)
    args.json_out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(payload))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())