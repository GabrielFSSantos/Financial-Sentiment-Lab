from unittest.mock import patch

from modules.scrapers.core.search import SearchHit
from modules.scrapers.config.loader import load_scrapers_configuration
from modules.scrapers.schema.outcomes import ScrapeOutcome
from modules.scrapers.sites.base import SiteScraper


def test_fetch_article_logs_rejection_outcome(project_root):
    configuration = load_scrapers_configuration(project_root=project_root)
    site = next(s for s in configuration.sites if s.key == "valor")
    scraper = SiteScraper(configuration, site)
    html = "<html><head><title>Curto</title></head><body><article><p>x</p></article></body></html>"
    attempts = []
    with patch("modules.scrapers.sites.base.fetch_text", return_value=html):
        record, miss = scraper._fetch_article(
            SearchHit(url="https://valor.globo.com/x/2024/01/01/a.ghtml", published="2024-01-01"),
            since_date=__import__("datetime").date(2024, 1, 1),
            until_date=__import__("datetime").date(2024, 12, 31),
            timeout=5,
            delay=0,
            min_chars=40,
            seen_urls=set(),
            state=None,
            collection_mode="strict",
            url_attempts=attempts,
        )
    assert record is None
    assert miss == "reject"
    assert attempts and attempts[-1].outcome in {
        ScrapeOutcome.BODY_MISSING,
        ScrapeOutcome.TITLE_ONLY,
        ScrapeOutcome.QUALITY_REJECTED,
    }


def test_greve_operacional_elegivel():
    from modules.datasets.annotation_eligibility import assess_annotation_focus, campaign_status

    v = assess_annotation_focus(
        "Greve na Sabesp afeta abastecimento",
        "Trabalhadores da Sabesp entraram em greve nesta segunda e a companhia "
        "informou redução de pressão em várias regiões da grande São Paulo.",
    )
    assert campaign_status(v) == "keep"