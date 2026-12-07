#!/usr/bin/env python3
"""Reconcilia runs jornalísticas sobrepostas (IDs e hashes textuais)."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

from modules.scrapers import PROJECT_ROOT

_CAMPAIGN = "sabesp_expansao_2026"


def _load_csv(path: Path) -> list[dict[str, str]]:
    try:
        csv.field_size_limit(min(sys.maxsize, 10_000_000))
    except OverflowError:
        csv.field_size_limit(10_000_000)
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def _text_hash(body: str) -> str:
    return hashlib.sha256((body or "").encode()).hexdigest()


def _load_run(
    run_id: str,
    *,
    csv_name: str,
) -> dict[str, dict[str, Any]]:
    csv_path = (
        PROJECT_ROOT
        / f"data/campaigns/{_CAMPAIGN}/scrapers/runs/{run_id}/raw/{csv_name}"
    )
    if not csv_path.is_file():
        return {}
    out: dict[str, dict[str, Any]] = {}
    for row in _load_csv(csv_path):
        rid = str(row.get("id") or "")
        if not rid:
            continue
        body = (row.get("noticia") or "").strip()
        out[rid] = {
            "id": rid,
            "url": row.get("url"),
            "data": (row.get("data") or "")[:10],
            "text_sha256": _text_hash(body),
            "text_len": len(body),
            "run_id": run_id,
        }
    return out


def reconcile(
    *,
    runs: list[str],
    csv_name: str,
    preferred_run: str | None = None,
) -> dict[str, Any]:
    by_run = {rid: _load_run(rid, csv_name=csv_name) for rid in runs}
    all_ids: set[str] = set()
    for m in by_run.values():
        all_ids |= set(m.keys())
    overlap_matrix: dict[str, list[str]] = {}
    text_conflicts: list[dict[str, Any]] = []
    distinct_per_run: dict[str, int] = {}
    for rid in runs:
        others = set()
        for oid in all_ids:
            if oid in by_run[rid]:
                others.add(oid)
        distinct_per_run[rid] = len(others)
    for oid in sorted(all_ids):
        present = [r for r in runs if oid in by_run[r]]
        overlap_matrix[oid] = present
        hashes = {r: by_run[r][oid]["text_sha256"] for r in present}
        if len(set(hashes.values())) > 1:
            text_conflicts.append(
                {
                    "id": oid,
                    "runs": present,
                    "text_sha256_by_run": hashes,
                }
            )
    union_ids = len(all_ids)
    baseline = runs[0] if runs else ""
    baseline_ids = set(by_run.get(baseline, {}).keys())
    new_vs_baseline: dict[str, list[str]] = {}
    for r in runs[1:]:
        new_vs_baseline[r] = sorted(set(by_run[r].keys()) - baseline_ids)
    def _pref_score(run_id: str) -> tuple[int, int, int]:
        rec = _run_recency_key(run_id)
        resume = 1 if "resume" in run_id else 0
        conflicts = sum(
            1
            for tc in text_conflicts
            if run_id in tc.get("runs", [])
            and len(tc.get("text_sha256_by_run", {})) > 1
            and run_id in tc["text_sha256_by_run"]
        )
        return (resume, rec, -conflicts)

    pref = preferred_run or max(runs, key=_pref_score)
    return {
        "schema_version": "journalistic_run_reconciliation_v1",
        "campaign_id": _CAMPAIGN,
        "csv_basename": csv_name,
        "runs": runs,
        "counts": {
            "union_distinct_ids": union_ids,
            "per_run_ids": {r: len(by_run.get(r, {})) for r in runs},
            "text_hash_conflicts": len(text_conflicts),
        },
        "new_ids_vs_first_run": new_vs_baseline,
        "text_conflicts": text_conflicts,
        "preferred_run_id": pref,
        "preference_reason": "resume_then_recency_then_fewer_text_conflicts",
    }


def _run_recency_key(run_id: str) -> int:
    import re

    m = re.search(r"_(\d{8})$", run_id)
    return int(m.group(1)) if m else 0


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--runs", nargs="+", required=True)
    p.add_argument("--csv", default="g1.csv")
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    report = reconcile(runs=list(args.runs), csv_name=args.csv)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(args.out)
    print(json.dumps(report["counts"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())