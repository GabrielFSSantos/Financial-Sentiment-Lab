#!/usr/bin/env python3
"""Auditoria de proveniência Sabesp CMS (bytes/sidecars) sem recoleta em massa."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from modules.scrapers import PROJECT_ROOT
from modules.scrapers.benchmark.cvm_sidecar_evidence import (
    link_csv_row_to_sidecar,
    load_site_sidecar_index,
    text_sha256_from_body,
)
from modules.scrapers.recollection.inventory import resolve_run_csv, read_csv

_DEFAULT_INV = (
    PROJECT_ROOT / "docs/research_trail/benchmark_inventory_individual_b58_20261212_190409.json"
)
_DEFAULT_PILOT = "pilot_sabesp_cms_provenance_b58_202205_20261213"


def _sha256_file(path: Path) -> str | None:
    if not path.is_file():
        return None
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json-out", type=Path, required=True)
    parser.add_argument("--inventory-json", type=Path, default=_DEFAULT_INV)
    parser.add_argument("--pilot-run-id", default=_DEFAULT_PILOT)
    args = parser.parse_args()

    inv = json.loads(args.inventory_json.read_text(encoding="utf-8"))
    dev = [r for r in inv.get("development") or [] if r.get("source") == "sabesp_noticias"]
    with_sha = sum(1 for r in dev if r.get("raw_sha256"))
    other_run_links = sum(
        1
        for r in dev
        if r.get("raw_sha256")
        and r.get("sidecar_link_method") == "record_id_sidecar_other_run"
    )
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

    pilot_run = str(args.pilot_run_id)
    pilot_path = resolve_run_csv(
        campaign_id="sabesp_expansao_2026", run_id=pilot_run, source="sabesp_noticias"
    )
    pilot_rows: list[dict[str, str]] = []
    csv_sha = None
    if pilot_path.is_file():
        pilot_rows = read_csv(pilot_path)
        csv_sha = hashlib.sha256(pilot_path.read_bytes()).hexdigest()

    pilot_sidecar_index = load_site_sidecar_index(
        campaign_id="sabesp_expansao_2026",
        site_key="sabesp_noticias",
        run_ids={pilot_run},
    )
    hash_checks: list[dict[str, object]] = []
    for row in pilot_rows:
        rid = str(row.get("id", ""))
        body = (row.get("noticia") or "").strip()
        body_sha = text_sha256_from_body(body) if body else ""
        meta, method = link_csv_row_to_sidecar(
            record_id=rid,
            run_id=pilot_run,
            sidecar_index=pilot_sidecar_index,
            body_text_sha256=body_sha or None,
        )
        declared = str((meta or {}).get("raw_sha256") or "")
        ref = str((meta or {}).get("raw_snapshot_reference") or "")
        ref_path = Path(ref) if ref.startswith("/") else PROJECT_ROOT / ref
        on_disk = _sha256_file(ref_path) if ref else None
        hash_checks.append(
            {
                "record_id": rid,
                "sidecar_link_method": method,
                "declared_raw_sha256": declared or None,
                "on_disk_sha256": on_disk,
                "hash_match": bool(declared and on_disk and declared == on_disk),
            }
        )

    payload = {
        "schema_version": "sabesp_cms_provenance_audit_v1",
        "wave": "B58-CONSOLIDATE",
        "pilot_run_id": pilot_run,
        "pilot_csv_rows": len(pilot_rows),
        "pilot_csv_sha256": csv_sha,
        "sabesp_noticias_development_rows": len(dev),
        "inventory_raw_sha256_populated": with_sha,
        "inventory_sidecar_other_run_with_raw": other_run_links,
        "sidecar_records_indexed": sum(len(v) for v in sidecar_index.values()),
        "sidecar_with_raw_sha256": indexed_with_raw,
        "pilot_hash_verification": {
            "rows_checked": len(hash_checks),
            "hash_match_count": sum(1 for h in hash_checks if h.get("hash_match")),
            "sample": hash_checks[:5],
        },
        "may_01_row_count": sum(
            1 for r in pilot_rows if str(r.get("data") or "").startswith("2022-05-01")
        ),
    }
    args.json_out.parent.mkdir(parents=True, exist_ok=True)
    args.json_out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(payload))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())