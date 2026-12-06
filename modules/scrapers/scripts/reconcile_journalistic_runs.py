#!/usr/bin/env python3
"""Reconcilia runs jornalísticas redundantes (IDs, URLs, hashes)."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

from modules.scrapers import PROJECT_ROOT
from modules.scrapers.schema.csv import normalize_url


def _load_csv(path: Path) -> list[dict[str, str]]:
    try:
        csv.field_size_limit(min(sys.maxsize, 10_000_000))
    except OverflowError:
        csv.field_size_limit(10_000_000)
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def _doc_fingerprint(row: dict[str, str]) -> dict[str, str]:
    body = (row.get("noticia") or "").strip()
    text_sha = hashlib.sha256(body.encode()).hexdigest() if body else ""
    return {
        "id": row.get("id", ""),
        "url": row.get("url", ""),
        "canonical_url": normalize_url(row.get("url", "") or ""),
        "text_sha256": text_sha,
        "csv_data": (row.get("data") or "")[:10],
    }


def _index_run(run_id: str, csv_name: str) -> dict[str, dict[str, str]]:
    path = (
        PROJECT_ROOT
        / f"data/campaigns/sabesp_expansao_2026/scrapers/runs/{run_id}/raw/{csv_name}"
    )
    if not path.is_file():
        return {}
    return {str(r.get("id")): _doc_fingerprint(r) for r in _load_csv(path) if r.get("id")}


def reconcile(
    *,
    preferred: str,
    others: list[tuple[str, str]],
) -> dict[str, Any]:
    """preferred: (run_id, csv_name) via split '::' """
    pref_run, pref_csv = preferred.split("::", 1)
    pref_idx = _index_run(pref_run, pref_csv)

    report: dict[str, Any] = {
        "schema_version": "journalistic_reconciliation_v1",
        "preferred": {"run_id": pref_run, "csv": pref_csv, "count": len(pref_idx)},
        "runs": [],
        "only_in_preferred": [],
        "only_in_other": [],
        "same_id_text_diff": [],
        "same_id_url_diff": [],
    }

    for run_id, csv_name in others:
        other_idx = _index_run(run_id, csv_name)
        run_rep = {
            "run_id": run_id,
            "csv": csv_name,
            "count": len(other_idx),
            "overlap_id": len(set(pref_idx) & set(other_idx)),
        }
        report["runs"].append(run_rep)
        for rid, pref in pref_idx.items():
            if rid not in other_idx:
                continue
            oth = other_idx[rid]
            if pref["text_sha256"] != oth["text_sha256"]:
                report["same_id_text_diff"].append({"id": rid, "preferred": pref_run, "other": run_id})
            if pref["canonical_url"] != oth["canonical_url"]:
                report["same_id_url_diff"].append({"id": rid, "preferred": pref_run, "other": run_id})

        only_other = set(other_idx) - set(pref_idx)
        only_pref = set(pref_idx) - set(other_idx)
        report["only_in_other"].extend(
            [{"id": i, "run_id": run_id, "csv": csv_name} for i in sorted(only_other)]
        )
        report["only_in_preferred"].extend(
            [{"id": i, "run_id": pref_run, "csv": pref_csv} for i in sorted(only_pref)]
        )

    report["only_in_preferred"] = report["only_in_preferred"][:50]
    report["only_in_other"] = report["only_in_other"][:50]
    return report


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--out",
        type=Path,
        default=PROJECT_ROOT / "docs/research_trail/journalistic_reconciliation_2023q3_b2_20261212.json",
    )
    args = parser.parse_args()

    sections = [
        reconcile(
            preferred="wave_b_journalistic_provisional_2023q3_20261211::g1.csv",
            others=[("wave_b_journalistic_g1_2023q3_20261211", "g1.csv")],
        ),
        reconcile(
            preferred="wave_b_journalistic_provisional_2023q3_20261211::valor.csv",
            others=[("wave_b_journalistic_valor_2023q3_20261211", "valor.csv")],
        ),
    ]
    payload = {
        "schema_version": "journalistic_reconciliation_bundle_v1",
        "period": "2023-Q3",
        "sections": sections,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print(args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())