"""Mapeia metadados de execução para estados de cobertura da matriz (expansão 2026)."""

from __future__ import annotations

from typing import Any, Mapping

from modules.scrapers.schema.outcomes import ScrapeOutcome, ScrapeRunMeta

COVERAGE_COMPLETE_ROUTES = "complete_for_defined_routes"
COVERAGE_PARTIAL_LIMIT = "partial_limit_reached"
COVERAGE_PARTIAL_PERIOD = "partial_current_period"
COVERAGE_FAILED_EXTRACTION = "failed_extraction"
COVERAGE_BLOCKED = "blocked_access"
COVERAGE_NOT_EXECUTED = "not_executed"
COVERAGE_NO_CANDIDATES = "no_candidates_found"
COVERAGE_NONE_ELIGIBLE = "candidates_none_eligible"
COVERAGE_DISCOVERY_FAILED = "discovery_failed"

TERMINAL_COMPLETE = frozenset({COVERAGE_COMPLETE_ROUTES})


def _discovery(discovery: Mapping[str, Any] | None) -> Mapping[str, Any]:
    if not discovery:
        return {}
    return discovery


def matrix_coverage_status(
    *,
    run_meta: ScrapeRunMeta | None,
    cell_error: str | None,
    playwright_skipped: bool,
    discovery: Mapping[str, Any] | None = None,
) -> str:
    disc = _discovery(discovery or (run_meta.discovery if run_meta else None))

    if playwright_skipped:
        return COVERAGE_BLOCKED
    if cell_error:
        low = cell_error.lower()
        if "playwright" in low or "blocked" in low or "403" in low:
            return COVERAGE_BLOCKED
        return COVERAGE_FAILED_EXTRACTION
    if run_meta is None:
        return COVERAGE_NOT_EXECUTED

    if disc.get("discovery_failed"):
        return COVERAGE_DISCOVERY_FAILED

    if run_meta.outcome in {
        ScrapeOutcome.LIMIT_ARTICLES_REACHED,
        ScrapeOutcome.LIMIT_FETCH_MISSES,
    }:
        return COVERAGE_PARTIAL_LIMIT

    limits = disc.get("limits_hit") or []
    if limits and not disc.get("routes_exhausted"):
        return COVERAGE_PARTIAL_LIMIT

    hits = int(run_meta.hits_seen or 0)
    eligible = int(run_meta.records_eligible or 0)

    if hits == 0:
        if disc.get("http_errors"):
            return COVERAGE_DISCOVERY_FAILED
        return COVERAGE_NO_CANDIDATES

    if eligible == 0:
        return COVERAGE_NONE_ELIGIBLE

    if disc and not disc.get("routes_exhausted", False):
        return COVERAGE_PARTIAL_PERIOD

    if eligible > 0:
        if disc.get("routes_exhausted"):
            return COVERAGE_COMPLETE_ROUTES
        return COVERAGE_PARTIAL_PERIOD

    return COVERAGE_PARTIAL_PERIOD


def is_cell_coverage_terminal(coverage_status: str | None) -> bool:
    return str(coverage_status or "") in TERMINAL_COMPLETE