#!/usr/bin/env python3
"""Validação editorial com URLs reais (amostra por portal) — requer rede."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from modules.datasets.corpus_quality import read_csv_dicts
from modules.scrapers import PROJECT_ROOT
from modules.scrapers.benchmark.editorial import compare_selectors, pick_recommended
from modules.scrapers.config.loader import load_scrapers_configuration
from modules.scrapers.core.http import fetch_text

PORTAL_PATTERNS = {
    "valor": re.compile(r"valor\.com", re.I),
    "g1": re.compile(r"g1\.globo\.com", re.I),
    "infomoney": re.compile(r"infomoney\.com\.br", re.I),
    "money_times": re.compile(r"moneytimes\.com\.br", re.I),
    "exame": re.compile(r"exame\.com", re.I),
}


def _pick_sample_url(strict_csv: Path, pattern: re.Pattern[str]) -> str | None:
    for row in read_csv_dicts(strict_csv):
        url = row.get("url", "")
        body = (row.get("noticia") or "").strip()
        if not url or len(body) < 120:
            continue
        if pattern.search(url):
            return url
    return None


def main() -> int:
    strict = PROJECT_ROOT / "data/water_utilities_corpus/articles_strict_sabesp.csv"
    configuration = load_scrapers_configuration(project_root=PROJECT_ROOT)
    portals: dict[str, Any] = {}
    blocked = 0
    ok = 0
    for portal, pattern in PORTAL_PATTERNS.items():
        url = _pick_sample_url(strict, pattern)
        if not url:
            portals[portal] = {"status": "no_sample_url", "note": "sem URL adequada no strict"}
            blocked += 1
            continue
        site = next((s for s in configuration.enabled_sites() if s.key == portal or portal in s.key), None)
        if site is None and portal == "g1":
            site = next(s for s in configuration.enabled_sites() if s.key == "g1_economia")
        if site is None:
            portals[portal] = {"status": "config_missing"}
            blocked += 1
            continue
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
            portals[portal] = {
                "status": "ok" if rec else "partial",
                "url": url,
                "recommended": rec,
                "candidates": [c.to_dict() for c in candidates],
            }
            if rec:
                ok += 1
            else:
                blocked += 1
        except Exception as exc:
            portals[portal] = {"status": "access_error", "url": url, "error": str(exc)[:160]}
            blocked += 1

    report = {
        "schema_version": "benchmark_editorial_real_1",
        "synthetic_benchmark": "tests/fixtures + modules/scrapers/scripts/benchmark_five_portals.py",
        "real_validation": portals,
        "summary": {
            "n_portals": len(PORTAL_PATTERNS),
            "n_ok": ok,
            "n_blocked_or_partial": blocked,
            "ok": ok >= 3,
        },
        "access_limitations": (
            "Amostras do strict histórico; paywall ou bloqueio HTTP contam como limitação legítima."
        ),
    }
    out = PROJECT_ROOT / "outputs/campaigns/sabesp_scraper_validation/benchmark_editorial_real.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(out)
    return 0 if report["summary"]["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())