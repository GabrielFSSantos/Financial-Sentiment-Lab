from modules.scrapers import PROJECT_ROOT
from modules.scrapers.campaign.loader import apply_campaign_to_overlay, load_campaign


def test_site_specific_queries_preserved_and_extended():
    campaign = load_campaign(
        PROJECT_ROOT / "configs/campaigns/sabesp_expansao_2026/campaign.yaml"
    )
    overlay = {
        "sites": {
            "midia_ninja": {
                "scraping": {
                    "search_queries": ["sabesp"],
                    "preserve_site_queries_only": True,
                }
            },
            "exame": {"scraping": {"search_queries": ["Sabesp", "água"]}},
        }
    }
    out = apply_campaign_to_overlay(overlay, campaign)
    ninja_q = out["sites"]["midia_ninja"]["scraping"]["search_queries"]
    assert ninja_q == ["sabesp"]
    exame_q = out["sites"]["exame"]["scraping"]["search_queries"]
    assert exame_q[0] == "Sabesp"
    assert "greve Sabesp" in exame_q