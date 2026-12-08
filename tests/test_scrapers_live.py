"""Testes live dos scrapers (rede real) — overlay da campanha Sabesp."""

from __future__ import annotations

import uuid
from pathlib import Path

import pytest
import yaml

from modules.scrapers.campaign.loader import apply_campaign_to_overlay, load_campaign
from modules.scrapers.config.loader import load_scrapers_configuration
from modules.scrapers.core.search import debug_discover_links
from modules.scrapers.sites.base import SiteScraper

ANCHOR_SINCE = "2024-03-01"
ANCHOR_UNTIL = "2024-03-31"
EXPANSION_CONFIG = "configs/scrapers_expansion.yaml"
CAMPAIGN_CONFIG = "configs/campaigns/sabesp_expansao_2026/campaign.yaml"

API_SITES = ("infomoney", "money_times", "exame")
PLAYWRIGHT_SITES = ("valor", "g1_economia")


def _campaign_scrapers_configuration(project_root: Path, *, site_key: str | None = None):
    campaign = load_campaign(project_root / CAMPAIGN_CONFIG)
    scrapers_path = project_root / EXPANSION_CONFIG
    overlay = yaml.safe_load(scrapers_path.read_text(encoding="utf-8"))
    overlay = apply_campaign_to_overlay(overlay, campaign)
    tmp_dir = project_root / "outputs" / "_pytest_live"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    tmp = tmp_dir / f"overlay_{site_key or 'all'}_{uuid.uuid4().hex[:10]}.yaml"
    tmp.write_text(yaml.dump(overlay, allow_unicode=True), encoding="utf-8")
    return load_scrapers_configuration(project_root=project_root, config_path=tmp)


@pytest.mark.network
@pytest.mark.parametrize("site_key", API_SITES)
def test_site_live_smoke_api(project_root, site_key: str) -> None:
    configuration = _campaign_scrapers_configuration(project_root, site_key=site_key)
    site = next(site for site in configuration.enabled_sites() if site.key == site_key)
    scraper = SiteScraper(configuration, site)
    records = scraper.scrape(since=ANCHOR_SINCE, until=ANCHOR_UNTIL)
    assert isinstance(records, list)
    if len(records) < 1:
        pytest.fail(
            f"{site_key}: 0 registros elegíveis em {ANCHOR_SINCE}–{ANCHOR_UNTIL} "
            "com overlay da campanha Sabesp (investigar descoberta/extração)."
        )


@pytest.mark.network
@pytest.mark.playwright
@pytest.mark.parametrize("site_key", PLAYWRIGHT_SITES)
def test_site_live_smoke_playwright(project_root, site_key: str) -> None:
    pytest.importorskip("playwright")
    configuration = _campaign_scrapers_configuration(project_root, site_key=site_key)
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
    scraper = SiteScraper(configuration, site)
    records = scraper.scrape(since=ANCHOR_SINCE, until=ANCHOR_UNTIL)
    assert isinstance(records, list)
    assert len(records) >= 1, (
        f"{site_key}: {in_window} links na janela mas 0 coletados"
    )