"""Regressão offline — adapters especializados importáveis (sem rede)."""

from __future__ import annotations

import pytest
import yaml

from modules.scrapers import PROJECT_ROOT
from modules.scrapers.pipeline.runner import import_scraper


def _campaign_specialized_adapters() -> tuple[str, ...]:
    expansion = yaml.safe_load(
        (PROJECT_ROOT / "configs/scrapers_expansion.yaml").read_text(encoding="utf-8")
    )
    campaign = yaml.safe_load(
        (PROJECT_ROOT / "configs/campaigns/sabesp_expansao_2026/campaign.yaml").read_text(
            encoding="utf-8"
        )
    )
    site_keys = set(campaign.get("sites") or [])
    adapters: set[str] = set()
    for key, site in (expansion.get("sites") or {}).items():
        if key not in site_keys:
            continue
        adapter = str(site.get("adapter") or "").strip()
        if adapter and not adapter.endswith("SiteScraper"):
            adapters.add(adapter)
    return tuple(sorted(adapters))


@pytest.mark.parametrize("adapter_path", _campaign_specialized_adapters())
def test_specialized_adapter_imports(adapter_path: str) -> None:
    cls = import_scraper(adapter_path)
    assert cls.__name__