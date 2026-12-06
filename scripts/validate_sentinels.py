#!/usr/bin/env python3
"""Validação ao vivo de URLs sentinela (extração + metadados, sem promover candidato)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from modules.scrapers import PROJECT_ROOT
from modules.scrapers.config.loader import load_scrapers_configuration
from modules.scrapers.core.search import SearchHit
from modules.scrapers.pipeline.runner import import_scraper

SENTINELS = {
    "agencia_brasil": [
        "https://agenciabrasil.ebc.com.br/meio-ambiente/noticia/2026-08/sabesp-alivia-restricao-sobre-consumo-de-agua",
    ],
    "exame": [
        "https://exame.com/insight/exclusivo-oferta-de-sabesp-deve-ter-fatia-primaria-de-r-5-bi-a-r-6-bi/",
    ],
}


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--site", action="append", dest="sites")
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    cfg_path = PROJECT_ROOT / "configs/scrapers_expansion.yaml"
    configuration = load_scrapers_configuration(project_root=PROJECT_ROOT, config_path=cfg_path)
    sites = args.sites or list(SENTINELS)
    results: list[dict] = []
    for site_key in sites:
        matches = configuration.enabled_sites(site_key=site_key)
        if not matches:
            continue
        site = matches[0]
        scraper = import_scraper(site.adapter)(configuration, site)
        for url in SENTINELS.get(site_key, []):
            hit = SearchHit(url=url, title="")
            record, miss = scraper._fetch_article(
                hit,
                since_date=__import__("datetime").date(2020, 1, 1),
                until_date=__import__("datetime").date(2030, 12, 31),
                timeout=30.0,
                delay=0.0,
                min_chars=40,
                seen_urls=set(),
                state=None,
                collection_mode="strict",
                url_attempts=[],
                search_query_label="sentinel",
            )
            results.append(
                {
                    "site": site_key,
                    "url": url,
                    "miss": miss,
                    "eligible": record is not None,
                    "titulo_len": len((record or {}).get("titulo", "")),
                    "noticia_len": len((record or {}).get("noticia", "")),
                }
            )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps({"results": results}, indent=2, ensure_ascii=False), encoding="utf-8")
    print(args.out)
    return 0 if all(r["eligible"] for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())