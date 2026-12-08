"""Testes live dos scrapers (rede real) — overlay da campanha Sabesp."""

from __future__ import annotations

import pytest

from modules.scrapers.core.search import debug_discover_links

from tests.scrapers_live_support import (
    assert_positive_discovery,
    campaign_scrapers_configuration,
    make_site_scraper,
)

ANCHOR_SINCE = "2024-03-01"
ANCHOR_UNTIL = "2024-03-31"
API_SITES = ("infomoney", "money_times", "exame")
PLAYWRIGHT_SITES = ("valor", "g1_economia")


@pytest.mark.network
@pytest.mark.parametrize("site_key", API_SITES)
def test_site_live_smoke_api(project_root, site_key: str) -> None:
    configuration = campaign_scrapers_configuration(project_root, site_key=site_key)
    site = next(site for site in configuration.enabled_sites() if site.key == site_key)
    scraper = make_site_scraper(configuration, site)
    records = scraper.scrape(since=ANCHOR_SINCE, until=ANCHOR_UNTIL)
    assert_positive_discovery(
        records, site_key=site_key, since=ANCHOR_SINCE, until=ANCHOR_UNTIL
    )


@pytest.mark.network
@pytest.mark.playwright
@pytest.mark.parametrize("site_key", PLAYWRIGHT_SITES)
def test_site_live_smoke_playwright(project_root, site_key: str) -> None:
    pytest.importorskip("playwright")
    configuration = campaign_scrapers_configuration(project_root, site_key=site_key)
    site = next(site for site in configuration.enabled_sites() if site.key == site_key)
    if not site.enabled:
        pytest.skip(f"{site_key} desabilitado na config")
    timeout = float(configuration.defaults.get("request_timeout", 30.0))
    debug_stats = debug_discover_links(
        scraping=site.scraping,
        queries=tuple(site.scraping.get("search_queries") or ("Sabesp",)),
        timeout=timeout,
        since=ANCHOR_SINCE,
        until=ANCHOR_UNTIL,
    )
    in_window = sum(item.in_window_count for item in debug_stats)
    if in_window == 0:
        pytest.fail(
            f"{site_key}: nenhum link na janela {ANCHOR_SINCE}–{ANCHOR_UNTIL} "
            "(campanha Sabesp; site ou busca indisponível)."
        )
    scraper = make_site_scraper(configuration, site)
    records = scraper.scrape(since=ANCHOR_SINCE, until=ANCHOR_UNTIL)
    assert_positive_discovery(
        records, site_key=site_key, since=ANCHOR_SINCE, until=ANCHOR_UNTIL
    )
    assert len(records) >= 1, (
        f"{site_key}: {in_window} links na janela mas 0 coletados"
    )