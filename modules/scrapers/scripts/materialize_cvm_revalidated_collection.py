"""Materializa coleção CVM revalidada (vinculação determinística por stable_id)."""

from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from modules.scrapers import PROJECT_ROOT
from modules.scrapers.benchmark.cvm_identity import (
    link_csv_row_to_revalidation,
    load_revalidation_index,
    structural_status_from_revalidation,
)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--revalidation",
        default="docs/research_trail/cvm_pdf_revalidation_20261206.json",
        type=Path,
    )
    parser.add_argument(
        "--csv-run",
        default="wave_b_cvm_pipeline_20261206b",
    )
    parser.add_argument(
        "--previous",
        type=Path,
        help="Coleção anterior (preservar histórico)",
    )
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()

    rev_path = PROJECT_ROOT / args.revalidation
    by_stable, by_record_id = load_revalidation_index(rev_path)

    csv_path = (
        PROJECT_ROOT
        / f"data/campaigns/sabesp_expansao_2026/scrapers/runs/{args.csv_run}/raw/cvm_ipe.csv"
    )
    try:
        csv.field_size_limit(min(sys.maxsize, 10_000_000))
    except OverflowError:
        csv.field_size_limit(10_000_000)
    rows = list(csv.DictReader(csv_path.open(encoding="utf-8", newline="")))

    collection: list[dict] = []
    link_methods: dict[str, int] = {}
    for row in rows:
        rid = row.get("id", "")
        url = row.get("url", "")
        rev_doc, method = link_csv_row_to_revalidation(
            row_id=str(rid),
            url=str(url),
            by_record_id=by_record_id,
            by_stable=by_stable,
        )
        link_methods[method] = link_methods.get(method, 0) + 1
        structural = structural_status_from_revalidation(rev_doc)
        collection.append(
            {
                "id": rid,
                "url": url,
                "csv_data": (row.get("data") or "")[:10],
                "titulo": (row.get("titulo") or "")[:120],
                "link_method": method,
                "stable_id": (rev_doc or {}).get("stable_id"),
                "structural_revalidation": structural,
                "corpus_eligible_structural": bool((rev_doc or {}).get("corpus_eligible")),
                "delivery_date": (rev_doc or {}).get("delivery_date"),
                "protocol": (rev_doc or {}).get("protocol"),
                "ipe_catalog_protocol": (rev_doc or {}).get("protocol"),
                "documental_len": (rev_doc or {}).get("documental_len"),
                "editorial_completeness": "pending_human",
                "quarantine": structural == "pdf_partial_revalidation",
            }
        )

    prev_sha = None
    if args.previous and args.previous.is_file():
        import hashlib

        prev_sha = hashlib.sha256(args.previous.read_bytes()).hexdigest()

    now_sp = datetime.now(ZoneInfo("America/Sao_Paulo")).isoformat()
    payload = {
        "schema_version": "cvm_revalidated_collection_v2",
        "generated_at": now_sp,
        "source_run": args.csv_run,
        "revalidation": args.revalidation.as_posix(),
        "link_policy": "record_id_from_sha256_stable_id_v1",
        "previous_collection_sha256": prev_sha,
        "link_methods": link_methods,
        "counts": {
            "rows": len(collection),
            "complete": sum(
                1 for c in collection if c["structural_revalidation"] == "pdf_complete_revalidation"
            ),
            "partial": sum(
                1 for c in collection if c["structural_revalidation"] == "pdf_partial_revalidation"
            ),
            "unlinked": sum(1 for c in collection if c["link_method"] == "unlinked"),
            "linked_by_record_id": link_methods.get("record_id_stable_hash", 0),
        },
        "documents": collection,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(payload["counts"], indent=2))
    return 0 if payload["counts"]["linked_by_record_id"] == len(collection) else 1


if __name__ == "__main__":
    raise SystemExit(main())