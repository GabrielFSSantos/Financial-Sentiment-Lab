#!/usr/bin/env python3
"""Recuperação dirigida URL-a-URL de pilotos institucionais (artefato suplementar, sem sobrescrever piloto)."""

from __future__ import annotations

import argparse
import json
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from modules.scrapers import PROJECT_ROOT
from modules.scrapers.config.loader import load_scrapers_configuration
from modules.scrapers.core.search import SearchHit
from modules.scrapers.recollection.institutional_pilot_urls import classify_institutional_pilot_url
from modules.scrapers.sites.institutional_public import InstitutionalPublicScraper


def _load_pilot_urls(path: Path) -> tuple[str, str, str, list[dict[str, str]]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    since = str(payload.get("since") or "")[:10]
    until = str(payload.get("until") or "")[:10]
    site = str(payload.get("site") or "").strip()
    rows = list(payload.get("urls_in_window") or [])
    return site, since, until, rows


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pilot-json", type=Path, required=True, help="JSON histórico (somente leitura)")
    parser.add_argument("--config", default="configs/scrapers_expansion.yaml")
    parser.add_argument("--json-out", type=Path, required=True, help="Classificação/recuperação suplementar")
    parser.add_argument("--run-id", default="", help="run_id para sidecar quando --recover")
    parser.add_argument(
        "--recover",
        action="store_true",
        help="Tenta fetch individual por URL (rede)",
    )
    args = parser.parse_args()

    site_key, since, until, legacy_urls = _load_pilot_urls(args.pilot_json)
    configuration = load_scrapers_configuration(
        project_root=PROJECT_ROOT,
        config_path=PROJECT_ROOT / args.config,
    )
    sites = configuration.enabled_sites(site_key=site_key)
    if not sites:
        raise SystemExit(f"site not enabled: {site_key}")
    site = sites[0]
    scraping = dict(site.scraping)
    if args.run_id:
        defaults = dict(configuration.defaults)
        defaults["campaign_run_id"] = args.run_id
    else:
        defaults = dict(configuration.defaults)
    scraper = InstitutionalPublicScraper(configuration, site)
    since_d = date.fromisoformat(since)
    until_d = date.fromisoformat(until)
    timeout = float(configuration.defaults.get("request_timeout", 60.0))
    min_chars = int(scraping.get("min_article_chars", 200))

    entries: list[dict[str, object]] = []
    for item in legacy_urls:
        url = str(item.get("url") or "").strip()
        published = str(item.get("published") or "")
        classification = classify_institutional_pilot_url(
            url=url, since=since, until=until, published=published
        )
        recovery: dict[str, object] = {"attempted": False}
        if args.recover and classification.get("surface_kind") == "document_artifact":
            recovery["attempted"] = True
            hit = SearchHit(url=url, title="", published=published)
            attempts: list = []
            record, kind = scraper._fetch_article(
                hit,
                since_date=since_d,
                until_date=until_d,
                timeout=timeout,
                delay=0,
                min_chars=min_chars,
                seen_urls=set(),
                state=None,
                collection_mode="strict",
                url_attempts=attempts,
            )
            recovery["outcome_kind"] = kind
            recovery["attempts"] = [a.to_json() if hasattr(a, "to_json") else str(a) for a in attempts]
            if record:
                recovery["record_id"] = record.get("id")
                recovery["csv_data"] = record.get("data")
                recovery["body_len"] = len(str(record.get("noticia") or ""))
            else:
                recovery["record_id"] = None
        entries.append(
            {
                "source_pilot": args.pilot_json.relative_to(PROJECT_ROOT).as_posix()
                if args.pilot_json.is_relative_to(PROJECT_ROOT)
                else str(args.pilot_json),
                "url": url,
                "legacy_published_field": published,
                "classification": classification,
                "recovery": recovery,
            }
        )

    payload = {
        "schema_version": "institutional_pilot_url_recovery_supplement_v1",
        "generated_at": datetime.now(ZoneInfo("America/Sao_Paulo")).isoformat(),
        "site": site_key,
        "since": since,
        "until": until,
        "legacy_in_window_count": len(legacy_urls),
        "strict_in_window_count": sum(
            1 for e in entries if (e.get("classification") or {}).get("strict_in_window")
        ),
        "entries": entries,
        "recover_network": bool(args.recover),
        "run_id": args.run_id or None,
    }
    args.json_out.parent.mkdir(parents=True, exist_ok=True)
    if args.json_out.exists() and args.json_out.stat().st_size > 0:
        raise SystemExit(f"refusing to overwrite: {args.json_out}")
    args.json_out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "out": str(args.json_out),
                "legacy": len(legacy_urls),
                "strict_in_window": payload["strict_in_window_count"],
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())