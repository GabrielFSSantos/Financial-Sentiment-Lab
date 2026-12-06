"""Recuperação dirigida de URLs jornalísticas para benchmark editorial."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

from modules.scrapers import PROJECT_ROOT
from modules.scrapers.benchmark.portal_hosts import portal_key_for_url

_PORTAL_TO_SITE = {
    "g1": "g1_economia",
    "infomoney": "infomoney",
    "money_times": "money_times",
    "valor": "valor",
    "exame": "exame",
}
from modules.scrapers.config.loader import load_scrapers_configuration
from modules.scrapers.core.search import SearchHit
from modules.scrapers.scripts.materialize_journalistic_benchmark_urls import _load_rows
from modules.scrapers.pipeline.runner import import_scraper
from datetime import date


def _hit(url: str) -> SearchHit:
    return SearchHit(url=url, title="", published="")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url-manifest", required=True, type=Path)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--max-per-portal", type=int, default=15)
    parser.add_argument("--portals", nargs="*", default=list(_PORTAL_TO_SITE))
    args = parser.parse_args()

    manifest = yaml.safe_load((PROJECT_ROOT / args.url_manifest).read_text(encoding="utf-8"))
    configuration = load_scrapers_configuration(project_root=PROJECT_ROOT)
    strict_rows = {
        r.get("url"): r
        for r in _load_rows(PROJECT_ROOT / "data/water_utilities_corpus/articles_strict_sabesp.csv")
    }

    out_dir = (
        PROJECT_ROOT
        / f"data/campaigns/sabesp_expansao_2026/scrapers/runs/{args.run_id}/raw"
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    summary: dict[str, Any] = {"portals": {}, "run_id": args.run_id}

    for portal in args.portals:
        block = (manifest.get("portals") or {}).get(portal) or {}
        urls = [u["url"] if isinstance(u, dict) else u for u in block.get("urls", [])]
        urls = urls[: args.max_per_portal]
        site_key = _PORTAL_TO_SITE.get(portal, portal)
        matches = configuration.enabled_sites(site_key=site_key)
        if not matches:
            summary["portals"][portal] = {"error": "site_disabled"}
            continue
        site = matches[0]
        scraper = import_scraper(site.adapter)(configuration, site)
        records: list[dict[str, str]] = []
        outcomes: dict[str, int] = {}
        for url in urls:
            record, miss = scraper._fetch_article(
                _hit(url),
                since_date=date(2018, 1, 1),
                until_date=date(2030, 12, 31),
                timeout=30.0,
                delay=0.0,
                min_chars=40,
                seen_urls=set(),
                state=None,
                collection_mode="strict",
                url_attempts=[],
                search_query_label="benchmark_directed",
            )
            key = miss or "ok"
            outcomes[key] = outcomes.get(key, 0) + 1
            hist = strict_rows.get(url) or {}
            body = (record or {}).get("noticia") or (record or {}).get("body") or ""
            rid = hist.get("id") or hashlib.sha256(url.encode()).hexdigest()[:12]
            prefix = portal if portal != "g1" else "g1_economia"
            records.append(
                {
                    "id": f"{prefix}_{rid}"[:64],
                    "data": (record or {}).get("data") or hist.get("data") or "",
                    "empresa": "Sabesp",
                    "setor": "Saneamento",
                    "ticker": "SBSP3",
                    "titulo": (record or {}).get("titulo") or hist.get("titulo") or "",
                    "noticia": body,
                    "fonte": portal,
                    "url": url,
                }
            )
        csv_name = f"{site_key}.csv" if site_key != "g1_economia" else "g1_economia.csv"
        if portal == "valor":
            csv_name = "valor.csv"
        out_csv = out_dir / csv_name
        with out_csv.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(
                handle,
                fieldnames=[
                    "id",
                    "data",
                    "empresa",
                    "setor",
                    "ticker",
                    "titulo",
                    "noticia",
                    "fonte",
                    "url",
                ],
            )
            writer.writeheader()
            writer.writerows(records)
        summary["portals"][portal] = {
            "urls_attempted": len(urls),
            "records_written": len(records),
            "outcomes": outcomes,
            "csv": out_csv.relative_to(PROJECT_ROOT).as_posix(),
        }

    meta_path = (
        PROJECT_ROOT
        / f"outputs/campaigns/sabesp_expansao_2026/scrape/meta/runs/{args.run_id}/journalistic_directed_summary.json"
    )
    meta_path.parent.mkdir(parents=True, exist_ok=True)
    summary["generated_at"] = datetime.now(ZoneInfo("America/Sao_Paulo")).isoformat()
    meta_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print(meta_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())