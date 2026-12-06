#!/usr/bin/env python3
"""Validação editorial com URLs reais — requer rede."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from modules.datasets.benchmark_protection import exclusion_reason, load_protection_manifest
from modules.datasets.corpus_quality import read_csv_dicts
from modules.scrapers import PROJECT_ROOT
from modules.scrapers.benchmark.editorial import compare_selectors, pick_recommended
from modules.scrapers.benchmark.portal_hosts import (
    PORTAL_HOST_SUFFIXES,
    PORTAL_SITE_KEYS,
    portal_key_for_url,
    url_matches_portal,
)
from modules.scrapers.config.loader import load_scrapers_configuration
from modules.scrapers.core.http import fetch_text


def _pick_sample_url(
    strict_csv: Path,
    portal: str,
    *,
    min_body: int = 120,
) -> str | None:
    for row in read_csv_dicts(strict_csv):
        url = row.get("url", "")
        body = (row.get("noticia") or "").strip()
        if not url or len(body) < min_body:
            continue
        if url_matches_portal(url, portal):
            return url
    if portal == "valor" and min_body > 80:
        return _pick_sample_url(strict_csv, portal, min_body=80)
    return None


def _urls_from_manifest(manifest: Path) -> dict[str, list[str]]:
    import yaml

    raw = yaml.safe_load(manifest.read_text(encoding="utf-8"))
    out: dict[str, list[str]] = {}
    for portal, block in (raw.get("portals") or {}).items():
        urls = []
        for item in block.get("urls") or []:
            if isinstance(item, str):
                urls.append(item)
            elif isinstance(item, dict) and item.get("url"):
                urls.append(str(item["url"]))
        out[str(portal)] = urls
    return out


def _site_for_portal(configuration, portal: str):
    site_key = PORTAL_SITE_KEYS.get(portal, portal)
    site = next((s for s in configuration.enabled_sites() if s.key == site_key), None)
    if site is None and portal == "g1":
        site = next((s for s in configuration.enabled_sites() if s.key == "g1_economia"), None)
    return site


def _evaluate_url(configuration, portal: str, url: str) -> dict[str, Any]:
    site = _site_for_portal(configuration, portal)
    if site is None:
        return {"status": "config_missing", "url": url}
    selectors = []
    bs = str(site.scraping.get("body_selector", "article p"))
    for part in bs.split(","):
        part = part.strip()
        if part:
            selectors.append((part.replace(" ", "_")[:24], part))
    try:
        html = fetch_text(url, timeout=30.0)
        candidates = compare_selectors(html, selectors)
        rec = pick_recommended(candidates)
        return {
            "status": "selector_ok" if rec else "selector_partial",
            "url": url,
            "hostname": portal_key_for_url(url),
            "recommended": rec,
            "note": "selector apenas; não é aprovação editorial",
        }
    except Exception as exc:
        return {"status": "access_error", "url": url, "error": str(exc)[:200]}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--strict-csv",
        default="data/water_utilities_corpus/articles_strict_sabesp.csv",
        type=Path,
    )
    parser.add_argument("--url-manifest", type=Path, help="YAML com URLs por portal")
    parser.add_argument(
        "--protection-manifest",
        type=Path,
        help="Exclusões científicas fail-closed (recomendado com --url-manifest)",
    )
    parser.add_argument("--out", type=Path)
    parser.add_argument("--portals", nargs="*", default=list(PORTAL_HOST_SUFFIXES))
    args = parser.parse_args()

    configuration = load_scrapers_configuration(project_root=PROJECT_ROOT)
    strict = PROJECT_ROOT / args.strict_csv
    strict_by_url = {r.get("url", ""): r for r in read_csv_dicts(strict)}
    protection = (
        load_protection_manifest(PROJECT_ROOT / args.protection_manifest, required=True)
        if args.protection_manifest
        else None
    )
    manifest_urls = _urls_from_manifest(args.url_manifest) if args.url_manifest else {}

    def _url_allowed(url: str) -> bool:
        if protection is None:
            return True
        row = strict_by_url.get(url) or {}
        rid = str(row.get("id") or "")
        return exclusion_reason(protection=protection, record_id=rid, url=url) is None

    portals: dict[str, Any] = {}
    for portal in args.portals:
        urls = [u for u in list(manifest_urls.get(portal) or []) if _url_allowed(u)]
        if not urls:
            sample = _pick_sample_url(strict, portal)
            if sample and _url_allowed(sample):
                urls = [sample]
        if not urls:
            portals[portal] = {
                "status": "no_sample_url",
                "legitimate_hosts": list(PORTAL_HOST_SUFFIXES.get(portal, ())),
            }
            continue
        results = [_evaluate_url(configuration, portal, u) for u in urls]
        portals[portal] = {
            "urls_tested": len(urls),
            "results": results,
            "selector_ok": sum(1 for r in results if r.get("status") == "selector_ok"),
        }

    now_sp = datetime.now(ZoneInfo("America/Sao_Paulo")).isoformat()
    report = {
        "schema_version": "benchmark_editorial_real_v2",
        "generated_at": now_sp,
        "real_validation": portals,
        "access_limitations": (
            "HTML atual; paywall/controles de acesso são limitação legítima. "
            "selector_ok ≠ aprovação editorial."
        ),
    }
    out = args.out or (
        PROJECT_ROOT / "outputs/campaigns/sabesp_scraper_validation/benchmark_editorial_real.json"
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())