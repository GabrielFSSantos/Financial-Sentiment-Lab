"""Smoke live — frentes C/D (9 fontes fora do trio financeiro + institucionais excluídos do B.16)."""

from __future__ import annotations

import uuid
from pathlib import Path

import pytest
import yaml

from modules.scrapers.campaign.loader import apply_campaign_to_overlay, load_campaign
from modules.scrapers.config.loader import load_scrapers_configuration
from modules.scrapers.sites.base import SiteScraper

ANCHOR_SINCE = "2024-03-01"
ANCHOR_UNTIL = "2024-03-31"
EXPANSION_CONFIG = "configs/scrapers_expansion.yaml"
CAMPAIGN_CONFIG = "configs/campaigns/sabesp_expansao_2026/campaign.yaml"

FRONTS_CD_SITES = (
    "g1_economia",
    "valor",
    "agencia_brasil",
    "agencia_publica",
    "arsesp",
    "cetesb",
    "sabesp_noticias",
    "midia_ninja",
    "mp_sp",
)


def _campaign_scrapers_configuration(project_root: Path, *, site_key: str | None = None):
    campaign = load_campaign(project_root / CAMPAIGN_CONFIG)
    overlay = yaml.safe_load((project_root / EXPANSION_CONFIG).read_text(encoding="utf-8"))
    overlay = apply_campaign_to_overlay(overlay, campaign)
    tmp_dir = project_root / "outputs" / "_pytest_live"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    tmp = tmp_dir / f"overlay_fronts_cd_{site_key or 'all'}_{uuid.uuid4().hex[:10]}.yaml"
    tmp.write_text(yaml.dump(overlay, allow_unicode=True), encoding="utf-8")
    return load_scrapers_configuration(project_root=project_root, config_path=tmp)


@pytest.mark.network
@pytest.mark.parametrize("site_key", FRONTS_CD_SITES)
def test_fronts_cd_live_smoke(project_root, site_key: str) -> None:
    if site_key in {"valor", "g1_economia"}:
        pytest.importorskip("playwright")
    configuration = _campaign_scrapers_configuration(project_root, site_key=site_key)
    site = next(site for site in configuration.enabled_sites() if site.key == site_key)
    if not site.enabled:
        pytest.skip(f"{site_key} desabilitado na config")
    scraper = SiteScraper(configuration, site)
    records = scraper.scrape(since=ANCHOR_SINCE, until=ANCHOR_UNTIL)
    assert isinstance(records, list)