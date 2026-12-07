#!/usr/bin/env python3
"""Contagens de resolução estrutural CVM (revalidação + sidecars por run)."""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter
from pathlib import Path

from modules.scrapers import PROJECT_ROOT
from modules.scrapers.benchmark.cvm_identity import (
    link_csv_row_to_revalidation,
    load_merged_revalidation_index,
    structural_status_from_revalidation,
)
from modules.scrapers.benchmark.cvm_sidecar_evidence import (
    link_csv_row_to_sidecar,
    load_cvm_sidecar_index,
    structural_status_from_sidecar,
    text_sha256_from_body,
)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--inputs-manifest",
        type=Path,
        default=PROJECT_ROOT
        / "configs/campaigns/sabesp_expansao_2026/datasets/p8_build_inputs_b4_20261207.json",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=PROJECT_ROOT / "docs/research_trail/cvm_sidecar_resolution_b4_20261207.json",
    )
    args = parser.parse_args()
    manifest = json.loads(args.inputs_manifest.read_text(encoding="utf-8"))
    reval = PROJECT_ROOT / "docs/research_trail/cvm_pdf_revalidation_20261206.json"
    coll = PROJECT_ROOT / "docs/research_trail/cvm_revalidated_collection_20261210.json"
    by_stable, by_record, conflicts = load_merged_revalidation_index(reval, coll)
    cvm_runs = sorted(
        {
            str(e["run_id"])
            for e in manifest.get("inputs") or []
            if e.get("source") == "cvm_ipe"
        }
    )
    sidecar_index = load_cvm_sidecar_index(
        campaign_id="sabesp_expansao_2026", run_ids=set(cvm_runs)
    )
    try:
        csv.field_size_limit(min(sys.maxsize, 10_000_000))
    except OverflowError:
        csv.field_size_limit(10_000_000)

    structural_counts: Counter[str] = Counter()
    link_counts: Counter[str] = Counter()
    per_run: dict[str, Counter[str]] = {}

    for run_id in cvm_runs:
        csv_path = (
            PROJECT_ROOT
            / f"data/campaigns/sabesp_expansao_2026/scrapers/runs/{run_id}/raw/cvm_ipe.csv"
        )
        if not csv_path.is_file():
            continue
        per_run.setdefault(run_id, Counter())
        with csv_path.open(encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                rid = str(row.get("id", ""))
                body = (row.get("noticia") or "").strip()
                doc, link_method = link_csv_row_to_revalidation(
                    row_id=rid,
                    url=str(row.get("url", "")),
                    by_record_id=by_record,
                    by_stable=by_stable,
                )
                structural = structural_status_from_revalidation(doc, link_method=link_method)
                if structural == "pdf_revalidation_unlinked":
                    structural = "pdf_not_in_revalidation_index"
                method = link_method
                if structural in {
                    "pdf_not_in_revalidation_index",
                    "identity_unconfirmed",
                } or link_method == "rad_protocol_hint_unconfirmed":
                    body_hash = text_sha256_from_body(body) if body else None
                    smeta, smethod = link_csv_row_to_sidecar(
                        record_id=rid,
                        run_id=run_id,
                        sidecar_index=sidecar_index,
                        body_text_sha256=body_hash,
                    )
                    if smeta and smethod != "text_sha256_conflict":
                        structural = structural_status_from_sidecar(smeta)
                        method = smethod
                    elif smethod == "text_sha256_conflict":
                        structural = "pdf_sidecar_text_hash_conflict"
                        method = smethod
                    elif smethod == "sidecar_missing":
                        method = "sidecar_missing"
                structural_counts[structural] += 1
                link_counts[method] += 1
                per_run[run_id][structural] += 1

    payload = {
        "schema_version": "cvm_sidecar_resolution_v1",
        "cvm_runs": cvm_runs,
        "sidecar_record_ids": len(sidecar_index),
        "index_conflicts": conflicts,
        "structural_counts": dict(structural_counts),
        "link_method_counts": dict(link_counts),
        "per_run_structural": {k: dict(v) for k, v in per_run.items()},
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print(args.out)
    print(json.dumps(payload["structural_counts"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())