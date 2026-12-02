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

FIXTURE_NAMES = {
    "valor": "valor_article.html",
    "g1": "g1_article.html",
    "infomoney": "infomoney_article.html",
    "money_times": "money_times_article.html",
    "exame": "exame_article.html",
}


def main() -> int:
    fixture_dir = PROJECT_ROOT / "tests/fixtures"
    report: dict = {
        "schema_version": "benchmark_editorial_2",
        "portals": {},
        "exame_historical_note": {
            "strict_corpus_title_only_exame_rows": 110,
            "strict_corpus_exame_rows": 112,
            "interpretation": (
                "Corpus histórico strict: 110/112 Exame são título-only; "
                "benchmark valida seletores com fixture sintética — recuperação "
                "depende de recoleta dirigida, não de paywall."
            ),
        },
    }
    missing = 0
    complete = 0
    for portal, selectors in PORTAL_SELECTORS.items():
        path = fixture_dir / FIXTURE_NAMES[portal]
        if not path.is_file():
            missing += 1
            report["portals"][portal] = {
                "status": "fixture_missing",
                "selectors": selectors,
            }
            continue
        candidates = compare_fixture_html(path, selectors)
        recommended = pick_recommended(candidates)
        partial = recommended is None
        if partial:
            report["portals"][portal] = {
                "status": "partial",
                "fixture": str(path),
                "candidates": [c.to_dict() for c in candidates],
                "recommended": recommended,
            }
        else:
            complete += 1
            report["portals"][portal] = {
                "status": "ok",
                "fixture": str(path),
                "candidates": [c.to_dict() for c in candidates],
                "recommended": recommended,
            }

    report["summary"] = {
        "n_portals": len(PORTAL_SELECTORS),
        "n_complete": complete,
        "n_missing": missing,
        "n_partial": len(PORTAL_SELECTORS) - complete - missing,
        "ok": missing == 0 and complete == len(PORTAL_SELECTORS),
    }

    out = PROJECT_ROOT / "outputs/campaigns/sabesp_scraper_validation/benchmark_editorial.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(out)
    return 0 if report["summary"]["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())