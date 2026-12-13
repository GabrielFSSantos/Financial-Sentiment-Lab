"""Rota `sabesp_cms_api` (Sabesp Notícias / Utilidade Pública) — sem rede."""

from __future__ import annotations

import base64
import json
from urllib.parse import parse_qs, urlparse

from modules.scrapers.core import search as search_mod
from modules.scrapers.core.search import discover_links_with_report, sabesp_cms_item_date
from modules.scrapers.sites import sabesp_portal
from modules.scrapers.sites.sabesp_portal import cms_article_html, cms_detail_url, decode_cms_content

_API = "https://api.example.test/cms-site/api/v1"
_SCRAPING = {
    "base_url": "https://www.sabesp.com.br",
    "cms_api_base": _API,
    "cms_api_per_page": 2,
    "cms_api_max_pages": 5,
}


def _page(items, *, total_items, total_pages, page):
    return json.dumps(
        {
            "totalItems": total_items,
            "itemsPerPage": 2,
            "currentPage": page,
            "totalPages": total_pages,
            "items": items,
        }
    )


def test_item_date_midnight_utc_is_day_precision_without_tz_shift():
    assert sabesp_cms_item_date("2024-07-30T00:00:00Z") == ("2024-07-30", "day")


def test_item_date_with_time_converts_to_sao_paulo():
    assert sabesp_cms_item_date("2022-05-30T16:30:00Z") == ("2022-05-30", "datetime")
    assert sabesp_cms_item_date("2022-06-01T02:00:00Z") == ("2022-05-31", "datetime")
    assert sabesp_cms_item_date("") == ("", "unknown")


def test_discovery_paginates_all_pages_and_marks_routes_exhausted(monkeypatch):
    news_pages = {
        1: [
            {"id": "a-30-05-2022", "title": "A", "date": "2022-05-30T16:30:00Z"},
            {"id": "b-20-05-2022", "title": "B", "date": "2022-05-20T12:00:00Z"},
        ],
        2: [{"id": "c-02-05-2022", "title": "C", "date": "2022-05-02T12:00:00Z"}],
    }

    def fake_fetch(url, *, timeout, headers=None):
        parsed = urlparse(url)
        qs = parse_qs(parsed.query)
        assert qs["startDate"] == ["01-05-2022"] and qs["endDate"] == ["31-05-2022"]
        page = int(qs["page"][0])
        if parsed.path.endswith("/news"):
            return _page(news_pages[page], total_items=3, total_pages=2, page=page)
        return _page([], total_items=0, total_pages=1, page=page)

    monkeypatch.setattr(search_mod, "fetch_text", fake_fetch)
    hits, report = discover_links_with_report(
        strategy="sabesp_cms_api",
        queries=("Sabesp",),
        scraping=_SCRAPING,
        timeout=5,
        since="2022-05-01",
        until="2022-05-31",
    )
    assert [h.url.rsplit("/", 1)[-1] for h in hits] == ["a-30-05-2022", "b-20-05-2022", "c-02-05-2022"]
    assert hits[0].url.startswith("https://www.sabesp.com.br/a-sabesp/central-noticias/noticias/")
    assert hits[0].published == "2022-05-30"
    assert report.routes_exhausted is True
    assert report.limits_hit == []
    assert report.stop_reason == "cms_api_pages_exhausted"
    news_q = next(q for q in report.query_pages if q["endpoint"] == "news")
    assert news_q["total_items"] == 3 and news_q["listed_in_window"] == 3


def test_discovery_repeated_page_is_a_limit_not_completion(monkeypatch):
    items = [
        {"id": "a-30-05-2022", "title": "A", "date": "2022-05-30T16:30:00Z"},
        {"id": "b-20-05-2022", "title": "B", "date": "2022-05-20T12:00:00Z"},
    ]

    def fake_fetch(url, *, timeout, headers=None):
        if "/notices" in url:
            return _page([], total_items=0, total_pages=1, page=1)
        return _page(items, total_items=6, total_pages=3, page=1)

    monkeypatch.setattr(search_mod, "fetch_text", fake_fetch)
    hits, report = discover_links_with_report(
        strategy="sabesp_cms_api",
        queries=(),
        scraping=_SCRAPING,
        timeout=5,
        since="2022-05-01",
        until="2022-05-31",
    )
    assert len(hits) == 2
    assert report.routes_exhausted is False
    assert any(l.startswith("cms_api_repeated_page") for l in report.limits_hit)


def test_discovery_page_cap_is_explicit_limit(monkeypatch):
    def fake_fetch(url, *, timeout, headers=None):
        if "/notices" in url:
            return _page([], total_items=0, total_pages=1, page=1)
        page = int(parse_qs(urlparse(url).query)["page"][0])
        return _page(
            [{"id": f"n{page}-x", "title": "x", "date": "2022-05-10T12:00:00Z"}],
            total_items=99,
            total_pages=99,
            page=page,
        )

    monkeypatch.setattr(search_mod, "fetch_text", fake_fetch)
    _hits, report = discover_links_with_report(
        strategy="sabesp_cms_api",
        queries=(),
        scraping=_SCRAPING,
        timeout=5,
        since="2022-05-01",
        until="2022-05-31",
    )
    assert "cms_api_max_pages=5:news" in report.limits_hit
    assert report.routes_exhausted is False


def test_discovery_http_error_without_hits_is_discovery_failed(monkeypatch):
    def fake_fetch(url, *, timeout, headers=None):
        raise RuntimeError("503 Service Unavailable")

    monkeypatch.setattr(search_mod, "fetch_text", fake_fetch)
    hits, report = discover_links_with_report(
        strategy="sabesp_cms_api",
        queries=(),
        scraping=_SCRAPING,
        timeout=5,
        since="2022-05-01",
        until="2022-05-31",
    )
    assert hits == []
    assert report.discovery_failed is True
    assert report.routes_exhausted is False


def test_detail_url_from_public_url():
    url = "https://www.sabesp.com.br/a-sabesp/central-noticias/utilidade-publica/sistema-x-30-07-2024"
    assert cms_detail_url(_API, search_mod._SABESP_CMS_DEFAULT_CHANNELS, url) == (
        f"{_API}/notices/sistema-x-30-07-2024"
    )
    assert cms_detail_url(_API, search_mod._SABESP_CMS_DEFAULT_CHANNELS, "https://www.sabesp.com.br/x") == ""


def test_decode_content_base64_and_summary_not_in_body():
    body_html = "<p>Primeiro par&aacute;grafo sobre a Sabesp.</p><ul><li>Bairro A</li></ul><p>Fim.</p>"
    encoded = base64.b64encode(body_html.encode()).decode()
    assert decode_cms_content(encoded) == body_html
    assert decode_cms_content("não-base64!!") == ""
    html = cms_article_html(
        {"title": "Manutenção", "summary": "Linha fina", "content": encoded},
        published="2024-07-30",
    )
    assert '<time datetime="2024-07-30">' in html
    assert "Linha fina" not in html
    assert "Bairro A" in html


def test_fetch_cms_article_short_notice_kept_by_common_gates(monkeypatch):
    from modules.scrapers.config.loader import load_scrapers_configuration
    from modules.scrapers.core.search import SearchHit

    body_html = (
        "<p>A Sabesp informa manutenção no Sistema Guarapiranga neste domingo, "
        "com restabelecimento previsto para segunda-feira.</p>"
    )
    payload = {
        "id": "sistema-guarapiranga-30-07-2024",
        "title": "Sistema Guarapiranga passa por manutenção",
        "summary": "Linha fina",
        "content": base64.b64encode(body_html.encode()).decode(),
        "date": "2024-07-30T00:00:00Z",
    }
    class _Resp:
        content = json.dumps(payload).encode("utf-8")
        encoding = "utf-8"
        headers = {"Content-Type": "application/json"}

    monkeypatch.setattr(sabesp_portal, "fetch_get", lambda *a, **k: _Resp())
    from modules.scrapers import PROJECT_ROOT

    configuration = load_scrapers_configuration(
        config_path=PROJECT_ROOT / "configs/scrapers_expansion.yaml"
    )
    site = next(s for s in configuration.sites if s.key == "sabesp_noticias")
    scraper = sabesp_portal.SabespPortalScraper(configuration, site)
    attempts: list = []
    hit = SearchHit(
        url="https://www.sabesp.com.br/a-sabesp/central-noticias/utilidade-publica/sistema-guarapiranga-30-07-2024",
        title=payload["title"],
        published="2024-07-30",
    )
    from datetime import date

    record, kind = scraper._fetch_article(
        hit,
        since_date=date(2024, 7, 1),
        until_date=date(2024, 7, 31),
        timeout=5,
        delay=0,
        min_chars=20,
        seen_urls=set(),
        state=None,
        collection_mode="strict",
        url_attempts=attempts,
    )
    assert kind == "ok", attempts
    assert record["data"] == "2024-07-30"
    assert record["url"] == hit.url
    assert "restabelecimento" in record["noticia"]
    assert "Linha fina" not in record["noticia"]
    sidecar = (
        PROJECT_ROOT
        / "outputs/campaigns/sabesp_expansao_2026/scrape/meta/sabesp_noticias_document_meta.jsonl"
    )
    assert sidecar.is_file()
    last = json.loads(sidecar.read_text(encoding="utf-8").strip().splitlines()[-1])
    meta = last.get("meta") or last
    assert meta.get("raw_sha256")
    assert meta.get("derived_html_sha256")
    assert meta.get("cms_detail_url")
