"""Mapeia metadados de execução para estados de cobertura da matriz (expansão 2026)."""

from __future__ import annotations

from datetime import date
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
COVERAGE_DISCOVERY_INCOMPLETE = "discovery_incomplete"
COVERAGE_ALL_INACCESSIBLE = "all_candidates_inaccessible"
COVERAGE_ALL_EXTRACTION_FAILED = "all_extraction_failed"
COVERAGE_RECOVERY_INCOMPLETE = "recovery_incomplete"

TERMINAL_COMPLETE = frozenset({COVERAGE_COMPLETE_ROUTES})

OPERATIONAL_OUTCOMES = frozenset(
    {
        ScrapeOutcome.FETCH_TIMEOUT.value,
        ScrapeOutcome.FETCH_ERROR.value,
        ScrapeOutcome.ACCESS_RESTRICTED.value,
    }
)
EXTRACTION_OUTCOMES = frozenset(
    {
        ScrapeOutcome.BODY_MISSING.value,
        ScrapeOutcome.TITLE_ONLY.value,
        ScrapeOutcome.PARTIAL_BODY.value,
        ScrapeOutcome.SHELL_NO_CONTENT.value,
        ScrapeOutcome.QUALITY_REJECTED.value,
        ScrapeOutcome.DATE_UNRESOLVED.value,
    }
)
PERTINENCE_OUTCOMES = frozenset(
    {
        ScrapeOutcome.ENTITY_NOT_FOUND.value,
        ScrapeOutcome.ENTITY_NOT_SUBSTANTIVE.value,
        ScrapeOutcome.DATE_OUT_OF_SCOPE.value,
    }
)


def _discovery(discovery: Mapping[str, Any] | None) -> Mapping[str, Any]:
    if not discovery:
        return {}
    return discovery


def _cell_period_still_open(cell_until: str | None) -> bool:
    if not cell_until:
        return False
    try:
        end = date.fromisoformat(cell_until[:10])
    except ValueError:
        return False
    return end >= date.today()


def _classify_zero_eligible(
    hits: int,
    url_outcomes: Mapping[str, int],
    recovery_summary: Mapping[str, Any] | None = None,
) -> str:
    total_attempts_early = sum(int(v) for v in url_outcomes.values())
    if recovery_summary is None and hits > 0 and total_attempts_early < hits:
        return COVERAGE_RECOVERY_INCOMPLETE
    recovery = dict(recovery_summary or {})
    unresolved_raw = recovery.get("urls_unresolved")
    if unresolved_raw is None and recovery_summary is not None:
        unresolved_raw = 0
    unresolved = int(unresolved_raw or 0)
    if unresolved > 0:
        return COVERAGE_RECOVERY_INCOMPLETE
    total_attempts = sum(int(v) for v in url_outcomes.values())
    if total_attempts <= 0:
        if hits > 0:
            return COVERAGE_RECOVERY_INCOMPLETE
        return COVERAGE_NONE_ELIGIBLE
    ops = sum(int(url_outcomes.get(k, 0)) for k in OPERATIONAL_OUTCOMES)
    blocked = int(url_outcomes.get(ScrapeOutcome.ACCESS_RESTRICTED.value, 0))
    extr = sum(int(url_outcomes.get(k, 0)) for k in EXTRACTION_OUTCOMES)
    pert = sum(int(url_outcomes.get(k, 0)) for k in PERTINENCE_OUTCOMES)
    if ops > 0 and pert > 0 and ops + pert >= hits:
        return COVERAGE_RECOVERY_INCOMPLETE
    if ops > 0 and pert > 0 and (ops + pert) < hits:
        return COVERAGE_RECOVERY_INCOMPLETE
    if ops >= hits and blocked >= ops:
        return COVERAGE_ALL_INACCESSIBLE
    if ops >= hits:
        return COVERAGE_ALL_EXTRACTION_FAILED
    if extr >= hits:
        return COVERAGE_ALL_EXTRACTION_FAILED
    if pert >= hits - ops:
        return COVERAGE_NONE_ELIGIBLE
    return COVERAGE_NONE_ELIGIBLE


def matrix_coverage_status(
    *,
    run_meta: ScrapeRunMeta | None,
    cell_error: str | None,
    playwright_skipped: bool,
    discovery: Mapping[str, Any] | None = None,
    cell_until: str | None = None,
) -> str:
    disc = _discovery(discovery or (run_meta.discovery if run_meta else None))
    url_outcomes = dict(run_meta.url_outcomes or {}) if run_meta else {}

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
    routes_exhausted = bool(disc.get("routes_exhausted"))
    if limits and not routes_exhausted:
        return COVERAGE_PARTIAL_LIMIT

    hits = int(run_meta.hits_seen or 0)
    eligible = int(run_meta.records_eligible or 0)

    if hits == 0:
        if disc.get("http_errors"):
            return COVERAGE_DISCOVERY_FAILED
        if routes_exhausted:
            return COVERAGE_NO_CANDIDATES
        return COVERAGE_DISCOVERY_INCOMPLETE

    if eligible == 0:
        if not routes_exhausted:
            if hits > 0 and sum(int(v) for v in url_outcomes.values()) > 0:
                return _classify_zero_eligible(
                    hits, url_outcomes, run_meta.recovery_summary if run_meta else None
                )
            return COVERAGE_DISCOVERY_INCOMPLETE
        return _classify_zero_eligible(
            hits, url_outcomes, run_meta.recovery_summary if run_meta else None
        )

    if not routes_exhausted:
        if _cell_period_still_open(cell_until):
            return COVERAGE_PARTIAL_PERIOD
        return COVERAGE_DISCOVERY_INCOMPLETE

    recovery = dict(run_meta.recovery_summary or {})
    unresolved = int(recovery.get("urls_unresolved", 0))
    if unresolved > 0:
        return COVERAGE_RECOVERY_INCOMPLETE

    return COVERAGE_COMPLETE_ROUTES


def is_cell_coverage_terminal(coverage_status: str | None) -> bool:
    return str(coverage_status or "") in TERMINAL_COMPLETE


def is_cell_resume_terminal(
    *,
    coverage_status: str | None,
    discovery: Mapping[str, Any] | None,
    expansion_mode: bool = False,
) -> bool:
    status = str(coverage_status or "")
    disc = _discovery(discovery)
    exhausted = bool(disc.get("routes_exhausted"))
    if status == COVERAGE_COMPLETE_ROUTES:
        return True
    if not expansion_mode:
        if status in {"", None}:
            return True
        return status in TERMINAL_COMPLETE
    if exhausted and status in {
        COVERAGE_NO_CANDIDATES,
        COVERAGE_NONE_ELIGIBLE,
        COVERAGE_ALL_INACCESSIBLE,
        COVERAGE_ALL_EXTRACTION_FAILED,
        COVERAGE_BLOCKED,
    }:
        return True
    return status in TERMINAL_COMPLETE