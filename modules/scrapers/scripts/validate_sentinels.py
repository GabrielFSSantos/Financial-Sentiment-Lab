#!/usr/bin/env python3
"""Validação ao vivo de URLs sentinela (extração + identidade; manifesto versionado)."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

import yaml

from modules.scrapers import PROJECT_ROOT
from modules.scrapers.config.loader import load_scrapers_configuration
from modules.scrapers.core.search import SearchHit
from modules.scrapers.pipeline.runner import import_scraper


def _load_manifest(path: Path) -> dict:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("manifesto sentinels inválido")
    return data


def main() -> int:
    p = argparse.ArgumentParser(description="Valida sentinelas de extração (acesso direto).")
    p.add_argument(
        "--manifest",
        type=Path,
        default=PROJECT_ROOT
        / "configs/campaigns/sabesp_expansao_2026/benchmark/sentinels.yaml",
    )
    p.add_argument("--config", type=Path, default=PROJECT_ROOT / "configs/scrapers_expansion.yaml")
    p.add_argument("--site", action="append", dest="sites", help="Filtra sites (default: required_sites).")
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()

    manifest = _load_manifest(args.manifest)
    required = [str(s) for s in manifest.get("required_sites") or []]
    sites_filter = args.sites or required
    if not sites_filter:
        print("Nenhum site obrigatório no manifesto.", file=sys.stderr)
        return 2

    sentinels = manifest.get("sentinels") or {}
    configuration = load_scrapers_configuration(project_root=PROJECT_ROOT, config_path=args.config)
    results: list[dict] = []
    missing: list[str] = []
    disabled: list[str] = []

    for site_key in sites_filter:
        entries = sentinels.get(site_key) or []
        if not entries:
            missing.append(site_key)
            continue
        matches = configuration.enabled_sites(site_key=site_key)
        if not matches:
            disabled.append(site_key)
            continue
        site = matches[0]
        scraper = import_scraper(site.adapter)(configuration, site)
        for spec in entries:
            url = str(spec.get("url", "")).strip()
            if not url:
                missing.append(f"{site_key}:url_vazia")
                continue
            since_s = str(spec.get("since", "2020-01-01"))[:10]
            until_s = str(spec.get("until", "2030-12-31"))[:10]
            min_chars = int(spec.get("min_chars", 40))
            since_date = date.fromisoformat(since_s)
            until_date = date.fromisoformat(until_s)
            hit = SearchHit(url=url, title="")
            record, miss = scraper._fetch_article(
                hit,
                since_date=since_date,
                until_date=until_date,
                timeout=30.0,
                delay=0.0,
                min_chars=min_chars,
                seen_urls=set(),
                state=None,
                collection_mode="strict",
                url_attempts=[],
                search_query_label="sentinel_direct",
            )
            body = (record or {}).get("noticia", "")
            title = (record or {}).get("titulo", "")
            results.append(
                {
                    "site": site_key,
                    "url": url,
                    "miss": miss,
                    "eligible": record is not None,
                    "titulo_len": len(title),
                    "noticia_len": len(body),
                    "window": [since_s, until_s],
                }
            )

    payload = {
        "manifest": str(args.manifest.relative_to(PROJECT_ROOT)),
        "required_sites": required,
        "results": results,
        "missing_sentinel_specs": missing,
        "disabled_sites": disabled,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print(args.out)

    expected = sum(len(sentinels.get(sk) or []) for sk in sites_filter if sk in sentinels)
    if expected == 0:
        return 2
    if disabled or missing:
        return 3
    if len(results) < expected:
        return 4
    if not results:
        return 2
    return 0 if all(r["eligible"] for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())