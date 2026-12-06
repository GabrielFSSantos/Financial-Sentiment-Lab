"""Materializa inventário individual de benchmark (desenvolvimento e aceitação)."""

from __future__ import annotations

import argparse
import csv
import hashlib
import sys
import json
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from modules.scrapers import PROJECT_ROOT


DEV_SOURCES: dict[str, tuple[str, str]] = {
    "cvm_ipe": ("wave_b_cvm_pipeline_20261206b", "cvm_ipe.csv"),
    "sabesp_ri": ("wave_b_ri_identity_revalidated_20261206", "sabesp_ri.csv"),
    "midia_ninja": ("wave_b_ninja_ap_2023", "midia_ninja.csv"),
    "agencia_publica": ("wave_b_ninja_ap_2023", "agencia_publica.csv"),
    "exame": ("pilot_6m_2024h1", "exame.csv"),
    "agencia_brasil": ("pilot_validate_20261206_v2", "agencia_brasil.csv"),
}


def _row_inventory(
    *,
    source: str,
    run_id: str,
    row: dict[str, str],
    set_name: str,
) -> dict:
    body = (row.get("noticia") or "").strip()
    text_hash = hashlib.sha256(body.encode()).hexdigest() if body else ""
    return {
        "id": row.get("id", ""),
        "source": source,
        "url": row.get("url", ""),
        "run_id": run_id,
        "data": (row.get("data") or "")[:10],
        "titulo": (row.get("titulo") or "")[:200],
        "text_sha256": text_hash,
        "body_len": len(body),
        "extraction_state": "complete_csv" if len(body) >= 40 else "partial_or_empty",
        "benchmark_set": set_name,
        "raw_sha256": None,
        "family_id": None,
        "exposure": "development",
    }


def _load_csv(run_id: str, filename: str) -> list[dict[str, str]]:
    try:
        csv.field_size_limit(min(sys.maxsize, 10_000_000))
    except OverflowError:
        csv.field_size_limit(10_000_000)
    path = (
        PROJECT_ROOT
        / f"data/campaigns/sabesp_expansao_2026/scrapers/runs/{run_id}/raw/{filename}"
    )
    if not path.is_file():
        return []
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument(
        "--exame-audit",
        default="docs/research_trail/exame_editorial_audit_20261208.json",
        type=Path,
    )
    args = parser.parse_args()
    now_sp = datetime.now(ZoneInfo("America/Sao_Paulo")).isoformat()
    dev_docs: list[dict] = []
    for source, (run_id, fname) in DEV_SOURCES.items():
        for row in _load_csv(run_id, fname):
            dev_docs.append(
                _row_inventory(source=source, run_id=run_id, row=row, set_name="development")
            )
    exame_second = _load_csv("pilot_spread_6m", "exame.csv")
    dev_urls = {(d["url"] or "").strip() for d in dev_docs if d["source"] == "exame"}
    acceptance: list[dict] = []
    for row in exame_second:
        url = (row.get("url") or "").strip()
        if url and url not in dev_urls:
            acceptance.append(
                _row_inventory(
                    source="exame",
                    run_id="pilot_spread_6m",
                    row=row,
                    set_name="acceptance_candidate",
                )
            )
    cvm_rows = [d for d in dev_docs if d["source"] == "cvm_ipe"]
    cvm_accept = [
        {**d, "benchmark_set": "acceptance_reserved", "exposure": "reserved_not_filled"}
        for d in cvm_rows[:0]
    ]
    payload = {
        "schema_version": "benchmark_inventory_individual_v1",
        "generated_at": now_sp,
        "timezone": "America/Sao_Paulo",
        "development": dev_docs,
        "acceptance_candidates": acceptance + cvm_accept,
        "counts": {
            "development_by_source": {},
            "development_total": len(dev_docs),
            "acceptance_candidates": len(acceptance),
        },
        "metrics": {
            "extraction_structural": {
                "cvm_ipe": {
                    "denominator": len(cvm_rows),
                    "complete_csv_rows": sum(
                        1 for d in cvm_rows if d["extraction_state"] == "complete_csv"
                    ),
                    "note": "editorial precision/recall require human reference",
                }
            }
        },
        "human_review_pending": [
            "exame_editorial_152",
            "pertinence_all_html_portals",
            "cvm_2_partial_pdfs",
        ],
    }
    by_src: dict[str, int] = {}
    for doc in dev_docs:
        by_src[doc["source"]] = by_src.get(doc["source"], 0) + 1
    payload["counts"]["development_by_source"] = by_src
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(payload["counts"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())