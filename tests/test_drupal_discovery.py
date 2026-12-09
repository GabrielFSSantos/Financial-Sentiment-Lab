"""Regressões da descoberta Drupal (Agência Brasil)."""

from unittest.mock import patch

from modules.scrapers.core.search import _drupal_fulltext, _drupal_fulltext_route_bases
from modules.scrapers.schema.discovery import DiscoveryReport


def _page(links: list[str]) -> str:
    lis = "".join(f'<li><a href="{u}">t</a></li>' for u in links)
    next_link = '<a rel="next" href="?pagina=2">next</a>' if links else ""
    return f"<html><body><ul>{lis}</ul>{next_link}</body></html>"


def test_drupal_fulltext_bases_ignore_listing_when_explicit_search_base():
    scraping = {
        "drupal_fulltext_search_bases": ["https://example.test/search"],
        "listing_urls": ["https://example.test/meio-ambiente"],
        "listing_ignore_queries": True,
    }
    bases = _drupal_fulltext_route_bases(scraping)
    assert bases == ["https://example.test/search"]


def test_drupal_continues_after_zero_add_page_with_later_hits():
    report = DiscoveryReport(strategy="drupal_fulltext", queries=("sabesp",))
    html_p1 = _page(["https://agenciabrasil.ebc.com.br/x/noticia/2024-01/old/"])
    html_p2 = (
        '<html><body><ul><li><a href="https://agenciabrasil.ebc.com.br/x/noticia/2024-06/sabesp-item/">t</a></li></ul></body></html>'
    )
    calls = [html_p1, html_p2]

    def fake_fetch(url, timeout=30.0):
        return calls.pop(0)

    scraping = {
        "drupal_search_bases": ["https://example.test/busca"],
        "base_url": "https://agenciabrasil.ebc.com.br",
        "listing_max_pages": 4,
        "listing_since": "2024-06-01",
        "listing_until": "2024-06-30",
        "article_url_pattern": r"/noticia/",
    }
    with patch("modules.scrapers.core.search.fetch_text", side_effect=fake_fetch):
        hits, rep = _drupal_fulltext(
            scraping=scraping, queries=("sabesp",), timeout=5.0, report=report
        )
    assert any("2024-06" in h.url for h in hits)
    assert len(rep.query_pages) >= 2
    assert rep.query_pages[0]["added"] == 0
    assert rep.query_pages[1]["added"] >= 1


def test_drupal_stops_on_repeated_page_not_early_zero_add():
    report = DiscoveryReport(strategy="drupal_fulltext", queries=("sabesp",))
    same = _page(["https://agenciabrasil.ebc.com.br/x/noticia/2024-06/a/"])

    def fake_fetch(url, timeout=30.0):
        return same

    scraping = {
        "drupal_search_bases": ["https://example.test/busca"],
        "listing_max_pages": 5,
        "listing_since": "2024-06-01",
        "listing_until": "2024-06-30",
        "article_url_pattern": r"/noticia/",
    }
    with patch("modules.scrapers.core.search.fetch_text", side_effect=fake_fetch):
        _hits, rep = _drupal_fulltext(
            scraping=scraping, queries=("sabesp",), timeout=5.0, report=report
        )
    assert rep.stop_reason == "drupal_pagination_ignored"
    assert rep.routes_exhausted is False