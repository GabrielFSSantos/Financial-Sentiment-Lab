from modules.scrapers.campaign.coverage_status import (
    COVERAGE_BLOCKED,
    COVERAGE_COMPLETE_ROUTES,
    COVERAGE_DISCOVERY_INCOMPLETE,
    COVERAGE_NO_CANDIDATES,
    COVERAGE_NONE_ELIGIBLE,
    COVERAGE_PARTIAL_LIMIT,
    COVERAGE_PARTIAL_PERIOD,
    COVERAGE_RECOVERY_INCOMPLETE,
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


def test_zero_hits_exhausted_is_no_candidates():
    meta = ScrapeRunMeta(
        site_key="agencia_brasil",
        outcome=ScrapeOutcome.ELIGIBLE,
        detail="completed",
        hits_seen=0,
        records_eligible=0,
        discovery={"routes_exhausted": True, "stop_reason": "drupal"},
    )
    assert (
        matrix_coverage_status(run_meta=meta, cell_error=None, playwright_skipped=False)
        == COVERAGE_NO_CANDIDATES
    )


def test_hits_without_eligible_uses_outcomes():
    meta = ScrapeRunMeta(
        site_key="exame",
        outcome=ScrapeOutcome.ELIGIBLE,
        detail="completed",
        hits_seen=2,
        records_eligible=0,
        discovery={"routes_exhausted": True},
        url_outcomes={"entity_not_found": 2},
    )
    assert (
        matrix_coverage_status(run_meta=meta, cell_error=None, playwright_skipped=False)
        == COVERAGE_NONE_ELIGIBLE
    )


def test_eligible_without_route_exhaustion_historical_month():
    meta = ScrapeRunMeta(
        site_key="exame",
        outcome=ScrapeOutcome.ELIGIBLE,
        detail="completed",
        hits_seen=12,
        records_eligible=3,
        discovery={"routes_exhausted": False, "limits_hit": ["api_max_pages=8"]},
    )
    assert (
        matrix_coverage_status(
            run_meta=meta,
            cell_error=None,
            playwright_skipped=False,
            cell_until="2024-07-31",
        )
        == COVERAGE_PARTIAL_LIMIT
    )


def test_recovery_incomplete_when_unresolved_urls_remain():
    meta = ScrapeRunMeta(
        site_key="valor",
        outcome=ScrapeOutcome.ELIGIBLE,
        detail="completed",
        hits_seen=100,
        records_eligible=60,
        discovery={"routes_exhausted": True},
        recovery_summary={
            "urls_discovered": 100,
            "urls_eligible": 60,
            "urls_rejected_justified": 20,
            "urls_unresolved": 20,
        },
    )
    assert (
        matrix_coverage_status(run_meta=meta, cell_error=None, playwright_skipped=False)
        == COVERAGE_RECOVERY_INCOMPLETE
    )


def test_complete_with_exhausted_routes_and_eligible():
    meta = ScrapeRunMeta(
        site_key="exame",
        outcome=ScrapeOutcome.ELIGIBLE,
        detail="completed",
        hits_seen=5,
        records_eligible=2,
        discovery={"routes_exhausted": True, "stop_reason": "wordpress_all_queries_exhausted"},
        recovery_summary={
            "urls_discovered": 5,
            "urls_eligible": 2,
            "urls_rejected_justified": 3,
            "urls_unresolved": 0,
        },
    )
    assert (
        matrix_coverage_status(run_meta=meta, cell_error=None, playwright_skipped=False)
        == COVERAGE_COMPLETE_ROUTES
    )


def test_open_calendar_period_partial():
    meta = ScrapeRunMeta(
        site_key="rss",
        outcome=ScrapeOutcome.ELIGIBLE,
        detail="completed",
        hits_seen=2,
        records_eligible=1,
        discovery={"routes_exhausted": False},
    )
    from datetime import date

    future_end = date.today().replace(day=28).isoformat()
    assert (
        matrix_coverage_status(
            run_meta=meta,
            cell_error=None,
            playwright_skipped=False,
            cell_until=future_end,
        )
        == COVERAGE_PARTIAL_PERIOD
    )


def test_classify_zero_eligible_unresolved_recovery_summary() -> None:
    from modules.scrapers.campaign.coverage_status import _classify_zero_eligible

    assert (
        _classify_zero_eligible(3, {"fetch_error": 1}, {"urls_unresolved": 2})
        == "recovery_incomplete"
    )


def test_classify_missing_recovery_summary_not_zero_unresolved() -> None:
    from modules.scrapers.campaign.coverage_status import _classify_zero_eligible

    assert (
        _classify_zero_eligible(10, {"access_restricted": 5, "entity_not_found": 5}, None)
        == COVERAGE_RECOVERY_INCOMPLETE
    )


def test_classify_mixed_ops_and_pertinence_not_none_eligible() -> None:
    from modules.scrapers.campaign.coverage_status import _classify_zero_eligible

    assert (
        _classify_zero_eligible(
            10,
            {"access_restricted": 5, "entity_not_found": 5},
            {"urls_unresolved": 0},
        )
        == COVERAGE_RECOVERY_INCOMPLETE
    )


def test_no_discovery_report_eligible_partial_incomplete():
    meta = ScrapeRunMeta(
        site_key="legacy",
        outcome=ScrapeOutcome.ELIGIBLE,
        detail="completed",
        hits_seen=2,
        records_eligible=1,
    )
    assert (
        matrix_coverage_status(
            run_meta=meta,
            cell_error=None,
            playwright_skipped=False,
            cell_until="2023-01-31",
        )
        == COVERAGE_DISCOVERY_INCOMPLETE
    )