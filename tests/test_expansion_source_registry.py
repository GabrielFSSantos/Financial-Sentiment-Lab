from __future__ import annotations

import yaml
from pathlib import Path

import pytest

from modules.scrapers import PROJECT_ROOT
from modules.scrapers.campaign.loader import apply_campaign_to_overlay, load_campaign

REQUIRED_SOURCES = frozenset(
    {
        "g1_economia",
        "infomoney",
        "money_times",
        "valor",
        "exame",
        "agencia_brasil",
        "midia_ninja",
        "agencia_publica",
        "sabesp_noticias",
        "sabesp_ri",
        "arsesp",
        "cetesb",
        "mp_sp",
        "cvm_ipe",
    }
)


@pytest.fixture(scope="module")
def expansion_bundle():
    campaign = load_campaign(
        PROJECT_ROOT / "configs/campaigns/sabesp_expansao_2026/campaign.yaml"
    )
    registry = yaml.safe_load(
        (
            PROJECT_ROOT / "configs/campaigns/sabesp_expansao_2026/source_registry.yaml"
        ).read_text(encoding="utf-8")
    )
    scrapers = yaml.safe_load(
        (PROJECT_ROOT / "configs/scrapers_expansion.yaml").read_text(encoding="utf-8")
    )
    return campaign, registry, scrapers


def test_registry_lists_fourteen_unique_sources(expansion_bundle) -> None:
    _campaign, registry, _scrapers = expansion_bundle
    sources = registry.get("sources") or []
    ids = [s["source_id"] for s in sources]
    assert len(ids) == 14
    assert len(set(ids)) == 14
    assert REQUIRED_SOURCES <= set(ids)


def test_campaign_sites_match_registry(expansion_bundle) -> None:
    campaign, registry, _scrapers = expansion_bundle
    reg_ids = {s["source_id"] for s in registry["sources"]}
    assert set(campaign.sites) == reg_ids


def test_scrapers_keys_for_registry_sources(expansion_bundle) -> None:
    _campaign, registry, scrapers = expansion_bundle
    site_keys = set((scrapers.get("sites") or {}).keys())
    for row in registry["sources"]:
        key = row.get("scrapers_key") or row["source_id"]
        assert key in site_keys, f"missing scrapers config for {key}"