"""Congela conjunto independente de aceitação (complemento expansão)."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from modules.scrapers import PROJECT_ROOT


def _load_csv(path: Path) -> list[dict[str, str]]:
    try:
        csv.field_size_limit(min(sys.maxsize, 10_000_000))
    except OverflowError:
        csv.field_size_limit(10_000_000)
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def _text_hash(row: dict[str, str]) -> str:
    body = (row.get("noticia") or "").strip()
    return hashlib.sha256(body.encode("utf-8")).hexdigest() if body else ""


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", default="cvm_ipe")
    parser.add_argument(
        "--dev-run",
        default="wave_b_cvm_pipeline_20261206b",
    )
    parser.add_argument(
        "--acceptance-run",
        required=True,
    )
    parser.add_argument("--limit", type=int, default=30)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()

    dev_csv = (
        PROJECT_ROOT
        / f"data/campaigns/sabesp_expansao_2026/scrapers/runs/{args.dev_run}/raw/{args.source}.csv"
    )
    acc_csv = (
        PROJECT_ROOT
        / f"data/campaigns/sabesp_expansao_2026/scrapers/runs/{args.acceptance_run}/raw/{args.source}.csv"
    )
    dev_rows = _load_csv(dev_csv)
    acc_rows = _load_csv(acc_csv)
    dev_ids = {r.get("id") for r in dev_rows}
    dev_hashes = {_text_hash(r) for r in dev_rows if _text_hash(r)}

    selected: list[dict] = []
    for row in acc_rows:
        rid = row.get("id")
        th = _text_hash(row)
        if not rid or rid in dev_ids:
            continue
        if th and th in dev_hashes:
            continue
        if len((row.get("noticia") or "")) < 200:
            continue
        selected.append(
            {
                "id": rid,
                "url": row.get("url"),
                "csv_data": (row.get("data") or "")[:10],
                "text_sha256": th,
                "titulo": (row.get("titulo") or "")[:120],
            }
        )
        if len(selected) >= args.limit:
            break

    payload = {
        "schema_version": "benchmark_independent_freeze_v1",
        "generated_at": datetime.now(ZoneInfo("America/Sao_Paulo")).isoformat(),
        "source": args.source,
        "dev_run": args.dev_run,
        "acceptance_run": args.acceptance_run,
        "selection_criteria": [
            "id not in development run",
            "text_sha256 not in development",
            "body_len >= 200",
            "collected before evaluator feedback on acceptance set",
        ],
        "independence_evidence": "temporal_partition_dev_q1_pilot_vs_acceptance_q2_provisional",
        "frozen": bool(selected),
        "n_selected": len(selected),
        "documents": selected,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"n_selected": len(selected)}, indent=2))
    return 0 if selected else 1


if __name__ == "__main__":
    raise SystemExit(main())