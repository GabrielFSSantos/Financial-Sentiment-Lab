from modules.scrapers.campaign.coverage_status import (
    COVERAGE_BLOCKED,
    COVERAGE_COMPLETE_ROUTES,
    COVERAGE_NO_CANDIDATES,
    COVERAGE_NONE_ELIGIBLE,
    COVERAGE_PARTIAL_LIMIT,
    COVERAGE_PARTIAL_PERIOD,
    matrix_coverage_status,
)
from modules.scrapers.schema.outcomes import ScrapeOutcome, ScrapeRunMeta


def test_partial_limit_when_article_cap_hit():
    meta = ScrapeRunMeta(
        site_key="valor",
        outcome=ScrapeOutcome.LIMIT_ARTICLES_REACHED,
        detail="max_articles_per_site=5000",
        hits_seen=10,
        records_eligible=5,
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


def test_zero_hits_is_not_complete():
    meta = ScrapeRunMeta(
        site_key="agencia_brasil",
        outcome=ScrapeOutcome.ELIGIBLE,
        detail="completed",
        hits_seen=0,
        records_eligible=0,
        discovery={"routes_exhausted": True, "stop_reason": "listing_no_new_urls"},
    )
    assert (
        matrix_coverage_status(run_meta=meta, cell_error=None, playwright_skipped=False)
        == COVERAGE_NO_CANDIDATES
    )


def test_hits_without_eligible():
    meta = ScrapeRunMeta(
        site_key="exame",
        outcome=ScrapeOutcome.ELIGIBLE,
        detail="completed",
        hits_seen=12,
        records_eligible=0,
        discovery={"routes_exhausted": True},
    )
    assert (
        matrix_coverage_status(run_meta=meta, cell_error=None, playwright_skipped=False)
        == COVERAGE_NONE_ELIGIBLE
    )


def test_eligible_without_route_exhaustion_is_partial():
    meta = ScrapeRunMeta(
        site_key="exame",
        outcome=ScrapeOutcome.ELIGIBLE,
        detail="completed",
        hits_seen=12,
        records_eligible=3,
        discovery={"routes_exhausted": False, "limits_hit": ["listing_max_pages=8"]},
    )
    assert (
        matrix_coverage_status(run_meta=meta, cell_error=None, playwright_skipped=False)
        == COVERAGE_PARTIAL_LIMIT
    )


def test_complete_only_with_exhausted_routes_and_eligible():
    meta = ScrapeRunMeta(
        site_key="exame",
        outcome=ScrapeOutcome.ELIGIBLE,
        detail="completed",
        hits_seen=5,
        records_eligible=2,
        discovery={"routes_exhausted": True, "stop_reason": "listing_no_new_urls"},
    )
    assert (
        matrix_coverage_status(run_meta=meta, cell_error=None, playwright_skipped=False)
        == COVERAGE_COMPLETE_ROUTES
    )


def test_no_discovery_report_with_eligible_defaults_partial():
    meta = ScrapeRunMeta(
        site_key="legacy",
        outcome=ScrapeOutcome.ELIGIBLE,
        detail="completed",
        hits_seen=2,
        records_eligible=1,
    )
    assert (
        matrix_coverage_status(run_meta=meta, cell_error=None, playwright_skipped=False)
        == COVERAGE_PARTIAL_PERIOD
    )