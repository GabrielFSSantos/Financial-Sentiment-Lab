from pathlib import Path

import yaml

from modules.scrapers.campaign.loader import apply_campaign_to_overlay, load_campaign


def test_load_sabesp_scraper_validation_campaign() -> None:
    path = Path("configs/campaigns/sabesp_scraper_validation/campaign.yaml")
    spec = load_campaign(path)
    assert spec.campaign_id == "sabesp_scraper_validation"
    assert "g1_economia" in spec.sites
    assert "Sabesp" in spec.discovery_queries


def test_apply_campaign_sets_queries_on_overlay(tmp_path: Path) -> None:
    campaign_path = tmp_path / "campaign.yaml"
    campaign_path.write_text(
        yaml.safe_dump(
            {
                "schema_version": "campaign_1",
                "campaign_id": "t",
                "entities_profile": {"config": "configs/entities.yaml"},
                "discovery": {"queries": ["AlphaCorp"]},
                "run_defaults": {},
                "paths": {},
                "sites": ["s1"],
            }
        ),
        encoding="utf-8",
    )
    spec = load_campaign(campaign_path)
    overlay = {"defaults": {}, "sites": {"s1": {"enabled": True, "scraping": {}}}}
    out = apply_campaign_to_overlay(overlay, spec)
    assert out["sites"]["s1"]["scraping"]["search_queries"] == ["AlphaCorp"]