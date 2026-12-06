"""Materializa coleção CVM revalidada (sem alterar CSV histórico)."""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path

from modules.scrapers import PROJECT_ROOT

_PROTO = re.compile(r"numProtocolo=(\d+)", re.I)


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
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()

    rev = json.loads((PROJECT_ROOT / args.revalidation).read_text(encoding="utf-8"))
    by_date_len: dict[tuple[str, int], dict] = {}
    for doc in rev.get("documents") or []:
        delivery = str(doc.get("delivery_date", ""))[:10]
        doc_len = int(doc.get("documental_len") or 0)
        if delivery and doc_len:
            by_date_len[(delivery, doc_len)] = doc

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
    for row in rows:
        rid = row.get("id", "")
        url = row.get("url", "")
        body_len = len((row.get("noticia") or ""))
        csv_data = (row.get("data") or "")[:10]
        rev_doc = by_date_len.get((csv_data, body_len))
        if rev_doc is None and csv_data and body_len:
            for (delivery, doc_len), candidate in by_date_len.items():
                if delivery == csv_data and abs(doc_len - body_len) <= 120:
                    rev_doc = candidate
                    break
        structural = str((rev_doc or {}).get("status", "unlinked"))
        collection.append(
            {
                "id": rid,
                "url": url,
                "csv_data": (row.get("data") or "")[:10],
                "titulo": (row.get("titulo") or "")[:120],
                "structural_revalidation": structural,
                "corpus_eligible_structural": bool((rev_doc or {}).get("corpus_eligible")),
                "delivery_date": (rev_doc or {}).get("delivery_date"),
                "protocol": (rev_doc or {}).get("protocol"),
                "stable_id": (rev_doc or {}).get("stable_id"),
                "editorial_completeness": "pending_human",
                "quarantine": structural == "partial",
            }
        )

    payload = {
        "schema_version": "cvm_revalidated_collection_v1",
        "source_run": args.csv_run,
        "revalidation": args.revalidation.as_posix(),
        "counts": {
            "rows": len(collection),
            "complete": sum(1 for c in collection if c["structural_revalidation"] == "complete"),
            "partial": sum(1 for c in collection if c["structural_revalidation"] == "partial"),
            "unlinked": sum(1 for c in collection if c["structural_revalidation"] == "unlinked"),
        },
        "documents": collection,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(payload["counts"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())