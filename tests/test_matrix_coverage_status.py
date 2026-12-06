from modules.scrapers.campaign.coverage_status import (
    COVERAGE_BLOCKED,
    COVERAGE_PARTIAL_LIMIT,
    matrix_coverage_status,
)
from modules.scrapers.schema.outcomes import ScrapeOutcome, ScrapeRunMeta


def test_partial_limit_when_article_cap_hit():
    meta = ScrapeRunMeta(
        site_key="valor",
        outcome=ScrapeOutcome.LIMIT_ARTICLES_REACHED,
        detail="max_articles_per_site=5000",
    )
    assert (
        matrix_coverage_status(run_meta=meta, cell_error=None, playwright_skipped=False)
        == COVERAGE_PARTIAL_LIMIT
    )


def test_blocked_on_playwright_skip():
    assert (
        matrix_coverage_status(run_meta=None, cell_error="x", playwright_skipped=True)
        == COVERAGE_BLOCKED
    )