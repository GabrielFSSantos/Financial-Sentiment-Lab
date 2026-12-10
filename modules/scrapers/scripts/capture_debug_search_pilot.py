#!/usr/bin/env python3
"""Captura URLs completas de debug-search para pilotos editoriais (artefato durável)."""

from __future__ import annotations

import argparse
import json
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from modules.scrapers import PROJECT_ROOT
from modules.scrapers.config.loader import load_scrapers_configuration
from modules.scrapers.core.search import (
    _date_from_article_url,
    _playwright_collect_query,
    discover_links_with_report,
)


def _parse_log_samples(path: Path) -> list[tuple[str, str]]:
    """Extrai pares (data, url) truncadas do log legado B.36."""
    pairs: list[tuple[str, str]] = []
    if not path.is_file():
        return pairs
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if "|" not in line or "http" not in line:
            continue
        date_part, url_part = line.split("|", 1)
        pairs.append((date_part.strip(), url_part.strip()))
    return pairs


def _urls_in_window(
    *,
    scraping: dict,
    query: str,
    timeout: float,
    since: str,
    until: str,
) -> tuple[int, int, list[dict[str, str]]]:
    strategy = str(scraping.get("search_strategy") or "playwright").strip().lower()
    since_d = date.fromisoformat(since[:10]) if since else None
    until_d = date.fromisoformat(until[:10]) if until else None
    urls: list[dict[str, str]] = []

    if strategy == "playwright":
        link_sets = _playwright_collect_query(scraping=scraping, query=query, timeout=timeout)
        for link in link_sets.in_window:
            item_date = _date_from_article_url(link)
            urls.append(
                {
                    "url": link,
                    "published": item_date.isoformat() if item_date else "",
                }
            )
        return len(link_sets.raw), len(link_sets.filtered), urls

    hits, _report = discover_links_with_report(
        strategy=strategy,
        queries=(query,),
        scraping=scraping,
        timeout=timeout,
        since=since,
        until=until,
    )
    for hit in hits:
        link = str(hit.url or "")
        if not link:
            continue
        item_date = _date_from_article_url(link)
        if item_date is None and hit.published:
            try:
                item_date = date.fromisoformat(str(hit.published)[:10])
            except ValueError:
                item_date = None
        if since_d and until_d and item_date and not (since_d <= item_date <= until_d):
            continue
        urls.append(
            {
                "url": link,
                "published": item_date.isoformat() if item_date else str(hit.published or ""),
            }
        )
    return len(hits), len(hits), urls


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--site", required=True)
    parser.add_argument("--since", required=True)
    parser.add_argument("--until", required=True)
    parser.add_argument("--query", default="Sabesp")
    parser.add_argument("--config", default="configs/scrapers_expansion.yaml")
    parser.add_argument("--legacy-log", type=Path, default=None)
    parser.add_argument("--json-out", type=Path, required=True)
    args = parser.parse_args()

    configuration = load_scrapers_configuration(
        project_root=PROJECT_ROOT,
        config_path=PROJECT_ROOT / args.config,
    )
    sites = configuration.enabled_sites(site_key=args.site)
    if not sites:
        raise SystemExit(f"site not enabled: {args.site}")
    site = sites[0]
    timeout = float(configuration.defaults.get("request_timeout", 30.0))
    scraping = dict(site.scraping)
    if args.since:
        scraping["playwright_since"] = args.since
    if args.until:
        scraping["playwright_until"] = args.until

    raw_count, filtered_count, urls = _urls_in_window(
        scraping=scraping,
        query=args.query,
        timeout=timeout,
        since=args.since,
        until=args.until,
    )
    legacy = _parse_log_samples(args.legacy_log) if args.legacy_log else []

    payload = {
        "schema_version": "debug_search_pilot_capture_v1",
        "generated_at": datetime.now(ZoneInfo("America/Sao_Paulo")).isoformat(),
        "site": args.site,
        "since": args.since,
        "until": args.until,
        "query": args.query,
        "config": args.config,
        "search_strategy": str(scraping.get("search_strategy") or "playwright"),
        "raw_count": raw_count,
        "filtered_count": filtered_count,
        "in_window_count": len(urls),
        "urls_in_window": urls,
        "legacy_log_sample_count": len(legacy),
    }
    args.json_out.parent.mkdir(parents=True, exist_ok=True)
    if args.json_out.exists() and args.json_out.stat().st_size > 0:
        raise SystemExit(f"refusing to overwrite: {args.json_out}")
    args.json_out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"out": str(args.json_out), "in_window": len(urls)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())