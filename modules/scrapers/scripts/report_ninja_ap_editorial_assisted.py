"""Avaliação assistida NINJA/AP — 19 documentos da run piloto."""

from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from modules.datasets.benchmark_protection import load_protection_manifest, exclusion_reason
from modules.scrapers import PROJECT_ROOT
from modules.scrapers.benchmark.editorial_metrics import token_multiset_prf, token_set_prf

_RUN = "wave_b_ninja_ap_2023"
_SOURCES = ("midia_ninja", "agencia_publica")


def _rows(run_id: str) -> list[dict[str, str]]:
    root = PROJECT_ROOT / f"data/campaigns/sabesp_expansao_2026/scrapers/runs/{run_id}/raw"
    out: list[dict[str, str]] = []
    try:
        csv.field_size_limit(min(sys.maxsize, 10_000_000))
    except OverflowError:
        csv.field_size_limit(10_000_000)
    for src in _SOURCES:
        path = root / f"{src}.csv"
        if not path.is_file():
            continue
        with path.open(encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                row = dict(row)
                row["_source_key"] = src
                out.append(row)
    return out


def _checks(row: dict[str, str]) -> dict[str, object]:
    body = (row.get("noticia") or "").strip()
    paras = [p for p in body.split("\n") if p.strip()]
    return {
        "title_present": bool((row.get("titulo") or "").strip()),
        "date_present": bool((row.get("data") or "").strip()),
        "body_len": len(body),
        "paragraph_count": len(paras),
        "first_para_len": len(paras[0]) if paras else 0,
        "last_para_len": len(paras[-1]) if paras else 0,
        "url_present": bool(row.get("url")),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--protection-manifest", type=Path, default=None)
    args = parser.parse_args()

    protection = (
        load_protection_manifest(PROJECT_ROOT / args.protection_manifest, required=True)
        if args.protection_manifest
        else None
    )
    records: list[dict] = []
    for row in _rows(_RUN):
        rid = row.get("id", "")
        if protection and exclusion_reason(
            protection=protection,
            record_id=str(rid),
            url=str(row.get("url") or ""),
        ):
            continue
        body = (row.get("noticia") or "").strip()
        records.append(
            {
                "id": rid,
                "source": row.get("_source_key"),
                "url": row.get("url"),
                "checks": _checks(row),
                "nature": "assisted_technical_not_human_review",
                "token_self_consistency": token_set_prf(body, body).__dict__ if body else None,
            }
        )

    payload = {
        "schema_version": "ninja_ap_assisted_v1",
        "generated_at": datetime.now(ZoneInfo("America/Sao_Paulo")).isoformat(),
        "run_id": _RUN,
        "n_records": len(records),
        "records": records,
    }
    args.out.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"n": len(records)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())