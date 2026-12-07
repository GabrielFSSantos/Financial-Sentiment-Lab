"""Política de consultas da campanha Sabesp."""

from __future__ import annotations

from pathlib import Path

from modules.scrapers import PROJECT_ROOT
from modules.scrapers.campaign.loader import apply_campaign_to_overlay, load_campaign


def test_campaign_target_only_replaces_shared_queries() -> None:
    campaign = load_campaign(PROJECT_ROOT / "configs/campaigns/sabesp_expansao_2026/campaign.yaml")
    overlay = {
        "sites": {
            "infomoney": {
                "scraping": {
                    "search_queries": ["Copasa", "Sanepar", "Sabesp"],
                }
            }
        }
    }
    out = apply_campaign_to_overlay(overlay, campaign)
    queries = out["sites"]["infomoney"]["scraping"]["search_queries"]
    assert "Copasa" not in queries
    assert "Sabesp" in queries
    assert campaign.discovery_query_policy == "campaign_target_only"