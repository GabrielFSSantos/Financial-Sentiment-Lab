"""Mapeia metadados de execução para estados de cobertura da matriz (expansão 2026)."""

from __future__ import annotations

from modules.scrapers.schema.outcomes import ScrapeOutcome, ScrapeRunMeta

COVERAGE_COMPLETE_ROUTES = "complete_for_defined_routes"
COVERAGE_PARTIAL_LIMIT = "partial_limit_reached"
COVERAGE_PARTIAL_PERIOD = "partial_current_period"
COVERAGE_FAILED_EXTRACTION = "failed_extraction"
COVERAGE_BLOCKED = "blocked_access"
COVERAGE_NOT_EXECUTED = "not_executed"


def matrix_coverage_status(
    *,
    run_meta: ScrapeRunMeta | None,
    cell_error: str | None,
    playwright_skipped: bool,
) -> str:
    if playwright_skipped:
        return COVERAGE_BLOCKED
    if cell_error:
        if "playwright" in cell_error.lower():
            return COVERAGE_BLOCKED
        return COVERAGE_FAILED_EXTRACTION
    if run_meta is None:
        return COVERAGE_NOT_EXECUTED
    if run_meta.outcome in {
        ScrapeOutcome.LIMIT_ARTICLES_REACHED,
        ScrapeOutcome.LIMIT_FETCH_MISSES,
    }:
        return COVERAGE_PARTIAL_LIMIT
    return COVERAGE_COMPLETE_ROUTES