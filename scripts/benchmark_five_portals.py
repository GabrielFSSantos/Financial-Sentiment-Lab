#!/usr/bin/env python3
"""Benchmark editorial offline — relatório JSON por fixture disponível."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from modules.scrapers import PROJECT_ROOT
from modules.scrapers.benchmark.editorial import compare_fixture_html, pick_recommended

PORTAL_SELECTORS: dict[str, list[tuple[str, str]]] = {
    "valor": [("valor_mc", ".content-text__container p"), ("article_p", "article p")],
    "g1": [("article_p", "article p"), ("content", ".content-text__container p")],
    "infomoney": [("article_p", "article p"), ("body", ".post-content p")],
    "money_times": [("article_p", "article p"), ("entry", ".entry-content p")],
    "exame": [("article_p", "article p"), ("body", ".mc-article-body p")],
}


def main() -> int:
    fixtures = {
        "valor": PROJECT_ROOT / "tests/fixtures/valor_article.html",
    }
    report: dict = {"portals": {}}
    for portal, selectors in PORTAL_SELECTORS.items():
        path = fixtures.get(portal)
        if path is None or not path.is_file():
            report["portals"][portal] = {"status": "fixture_missing", "selectors": selectors}
            continue
        candidates = compare_fixture_html(path, selectors)
        report["portals"][portal] = {
            "fixture": str(path),
            "candidates": [c.to_dict() for c in candidates],
            "recommended": pick_recommended(candidates),
        }
    out = PROJECT_ROOT / "outputs/campaigns/sabesp_scraper_validation/benchmark_editorial.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())