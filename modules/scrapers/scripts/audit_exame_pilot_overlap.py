"""Reconcilia registros Exame dos pilotos 6m (99+53) — URLs únicas, sem somar como válidos."""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

from modules.scrapers import PROJECT_ROOT


def _read_csv_urls(path: Path) -> list[dict[str, str]]:
    if not path.is_file():
        return []
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--pilot-json",
        default="docs/research_trail/expansion_pilot_6m.json",
        type=Path,
    )
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    meta = json.loads((PROJECT_ROOT / args.pilot_json).read_text(encoding="utf-8"))
    rows_by_run: dict[str, list[dict[str, str]]] = {}
    all_urls: set[str] = set()
    runs_map = meta.get("runs") or {}
    for run_id in runs_map:
        csv_rel = f"data/campaigns/sabesp_expansao_2026/scrapers/runs/{run_id}/raw/exame.csv"
        csv_path = PROJECT_ROOT / csv_rel
        rows = _read_csv_urls(csv_path)
        rows_by_run[run_id] = rows
        for row in rows:
            url = (row.get("url") or row.get("link") or "").strip()
            if url:
                all_urls.add(url)
    overlap = 0
    if len(rows_by_run) >= 2:
        keys = list(rows_by_run)
        urls_a = {(r.get("url") or "").strip() for r in rows_by_run[keys[0]]}
        urls_b = {(r.get("url") or "").strip() for r in rows_by_run[keys[1]]}
        overlap = len(urls_a & urls_b)
    payload = {
        "schema_version": "exame_pilot_audit_v1",
        "runs": {k: len(v) for k, v in rows_by_run.items()},
        "rows_total_summed": sum(len(v) for v in rows_by_run.values()),
        "unique_urls": len(all_urls),
        "overlap_between_first_two_runs": overlap,
        "note": "152 somados ≠ documentos únicos; validar corpo e paywall por URL",
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(payload, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())