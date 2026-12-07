#!/usr/bin/env python3
"""Diagnóstico estrutural dos registros CVM no inventário de um build P8."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

from modules.scrapers import PROJECT_ROOT
from modules.scrapers.benchmark.cvm_identity import (
    link_csv_row_to_revalidation,
    load_merged_revalidation_index,
    structural_status_from_revalidation,
)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--inventory",
        type=Path,
        default=PROJECT_ROOT
        / "data/campaigns/sabesp_expansao_2026/datasets/candidates/p8_provisional_b2_20261212/inventory.jsonl",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=PROJECT_ROOT / "docs/research_trail/cvm_structural_diagnosis_b3_20261206.json",
    )
    args = parser.parse_args()
    rev = PROJECT_ROOT / "docs/research_trail/cvm_pdf_revalidation_20261206.json"
    coll = PROJECT_ROOT / "docs/research_trail/cvm_revalidated_collection_20261210.json"
    by_stable, by_record, conflicts = load_merged_revalidation_index(rev, coll)

    rows: list[dict] = []
    counts: Counter[str] = Counter()
    for line in args.inventory.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        rec = json.loads(line)
        if rec.get("source") != "cvm_ipe":
            continue
        doc, method = link_csv_row_to_revalidation(
            row_id=str(rec.get("id", "")),
            url=str(rec.get("url", "")),
            by_record_id=by_record,
            by_stable=by_stable,
        )
        structural = structural_status_from_revalidation(doc, link_method=method)
        if structural == "pdf_revalidation_unlinked":
            structural = "pdf_not_in_revalidation_index"
        diagnosis = structural
        if method == "rad_protocol_hint_unconfirmed":
            diagnosis = "identity_unconfirmed_protocol_hint"
        elif doc and method == "record_id_stable_hash":
            diagnosis = structural
        elif not doc:
            diagnosis = "evidence_missing"
        counts[diagnosis] += 1
        rows.append(
            {
                "id": rec.get("id"),
                "run_id": rec.get("run_id"),
                "link_method": method,
                "structural": structural,
                "diagnosis": diagnosis,
                "protocol_hint": (doc or {}).get("protocol"),
                "stable_id": (doc or {}).get("stable_id"),
            }
        )

    payload = {
        "schema_version": "cvm_structural_diagnosis_v1",
        "inventory": str(args.inventory.relative_to(PROJECT_ROOT)),
        "cvm_records": len(rows),
        "counts_by_diagnosis": dict(counts),
        "index_conflicts": conflicts,
        "documents": rows,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print(args.out)
    print(json.dumps({"cvm_records": len(rows), "counts": dict(counts)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())