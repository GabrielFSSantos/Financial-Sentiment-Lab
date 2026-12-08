"""Helpers compartilhados para testes live de scrapers (campanha Sabesp)."""

from __future__ import annotations

import uuid
from pathlib import Path

import yaml

from modules.scrapers.campaign.loader import apply_campaign_to_overlay, load_campaign
from modules.scrapers.config.loader import ScrapersConfiguration, SiteConfiguration, load_scrapers_configuration
from modules.scrapers.pipeline.runner import import_scraper

EXPANSION_CONFIG = "configs/scrapers_expansion.yaml"
CAMPAIGN_CONFIG = "configs/campaigns/sabesp_expansao_2026/campaign.yaml"


def campaign_scrapers_configuration(
    project_root: Path, *, site_key: str | None = None
) -> ScrapersConfiguration:
    campaign = load_campaign(project_root / CAMPAIGN_CONFIG)
    overlay = yaml.safe_load((project_root / EXPANSION_CONFIG).read_text(encoding="utf-8"))
    overlay = apply_campaign_to_overlay(overlay, campaign)
    tmp_dir = project_root / "outputs" / "_pytest_live"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    tmp = tmp_dir / f"overlay_{site_key or 'all'}_{uuid.uuid4().hex[:10]}.yaml"
    tmp.write_text(yaml.dump(overlay, allow_unicode=True), encoding="utf-8")
    return load_scrapers_configuration(project_root=project_root, config_path=tmp)


def make_site_scraper(configuration: ScrapersConfiguration, site: SiteConfiguration):
    scraper_cls = import_scraper(site.adapter)
    return scraper_cls(configuration, site)


def assert_positive_discovery(
    records: list,
    *,
    site_key: str,
    since: str,
    until: str,
    min_records: int = 1,
) -> None:
    """Contrato de descoberta positiva — lista vazia é falha explícita."""
    if not isinstance(records, list):
        raise AssertionError(f"{site_key}: scrape não retornou lista")
    if len(records) < min_records:
        raise AssertionError(
            f"{site_key}: {len(records)} registros (<{min_records}) em {since}–{until} "
            "(descoberta/extração; não confundir com smoke de conectividade)."
        )
    sample = records[0]
    for key in ("titulo", "noticia", "url"):
        if hasattr(sample, "get"):
            val = sample.get(key)
        else:
            val = getattr(sample, key, None)
        if key == "url" and not str(val or "").strip():
            raise AssertionError(f"{site_key}: registro sem URL em descoberta positiva")