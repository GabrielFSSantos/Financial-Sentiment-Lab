"""Seleciona URLs de benchmark jornalístico a partir do strict histórico."""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import yaml

import hashlib

from modules.datasets.benchmark_protection import BenchmarkProtectionError, exclusion_reason
from modules.datasets.protection_load import load_protection_for_development
from modules.scrapers import PROJECT_ROOT
from modules.scrapers.benchmark.portal_hosts import portal_key_for_url


def _load_rows(path: Path) -> list[dict[str, str]]:
    try:
        csv.field_size_limit(min(sys.maxsize, 10_000_000))
    except OverflowError:
        csv.field_size_limit(10_000_000)
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def _select_diverse(rows: list[dict[str, str]], *, limit: int) -> list[dict[str, str]]:
    by_year: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in rows:
        data = (row.get("data") or row.get("date") or "")[:4]
        by_year[data or "unknown"].append(row)
    picked: list[dict[str, str]] = []
    years = sorted(by_year.keys())
    idx = 0
    while len(picked) < limit and years:
        year = years[idx % len(years)]
        bucket = by_year[year]
        if bucket:
            picked.append(bucket.pop(0))
            if not bucket:
                years = [y for y in years if by_year[y]]
        idx += 1
        if idx > limit * len(by_year) + 5:
            break
    return picked[:limit]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--strict-csv",
        default="data/water_utilities_corpus/articles_strict_sabesp.csv",
        type=Path,
    )
    parser.add_argument("--per-portal", type=int, default=30)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument(
        "--protection-manifest",
        default="configs/campaigns/sabesp_expansao_2026/benchmark/scientific_protection_manifest.json",
        type=Path,
    )
    parser.add_argument(
        "--skip-freshness",
        action="store_true",
        help="Somente offline/CI sem fontes formation",
    )
    args = parser.parse_args()

    manifest_path = PROJECT_ROOT / args.protection_manifest
    try:
        protection = load_protection_for_development(
            manifest_path,
            require_freshness=not args.skip_freshness,
        )
    except BenchmarkProtectionError:
        if args.skip_freshness:
            from modules.datasets.benchmark_protection import load_protection_manifest

            protection = load_protection_manifest(manifest_path, required=True)
        else:
            raise
    rows = _load_rows(PROJECT_ROOT / args.strict_csv)
    by_portal: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in rows:
        url = row.get("url", "")
        portal = portal_key_for_url(url)
        if not portal:
            continue
        body = (row.get("noticia") or "").strip()
        if len(body) < 80:
            continue
        rid = row.get("id", "")
        text_h = hashlib.sha256(body.encode("utf-8")).hexdigest() if body else ""
        if exclusion_reason(
            protection=protection,
            record_id=str(rid),
            url=url,
            text_sha256=text_h,
            family_id="",
        ):
            continue
        by_portal[portal].append(row)

    exclusion_counts: dict[str, int] = {}
    portals_out: dict[str, Any] = {}
    for portal in ("g1", "infomoney", "money_times", "valor", "exame"):
        pool = by_portal.get(portal, [])
        selected = _select_diverse(pool, limit=args.per_portal)
        portals_out[portal] = {
            "available_in_strict": len(pool),
            "selected": len(selected),
            "urls": [
                {
                    "url": r.get("url"),
                    "id": r.get("id"),
                    "data": (r.get("data") or "")[:10],
                    "body_len": len((r.get("noticia") or "")),
                }
                for r in selected
            ],
        }

    payload = {
        "schema_version": "journalistic_benchmark_urls_v1",
        "generated_at": datetime.now(ZoneInfo("America/Sao_Paulo")).isoformat(),
        "source": args.strict_csv.as_posix(),
        "note": "Strict histórico autorizado; exclusões fail-closed via scientific_protection_manifest",
        "protection_manifest": args.protection_manifest.as_posix(),
        "protection_manifest_sha256": hashlib.sha256(
            (PROJECT_ROOT / args.protection_manifest).read_bytes()
        ).hexdigest(),
        "portals": portals_out,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    if args.out.suffix in {".yaml", ".yml"}:
        args.out.write_text(
            yaml.safe_dump(
                {"version": 1, "portals": portals_out},
                allow_unicode=True,
                sort_keys=False,
            ),
            encoding="utf-8",
        )
    else:
        args.out.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: v["selected"] for k, v in portals_out.items()}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())