"""Consolidação de cobertura a partir de células da matriz (run / backlog)."""

from __future__ import annotations

from datetime import date
from typing import Any, Mapping

from modules.scrapers.campaign.coverage_status import (
    COVERAGE_COMPLETE_ROUTES,
    COVERAGE_DISCOVERY_INCOMPLETE,
    COVERAGE_NO_CANDIDATES,
    COVERAGE_NOT_EXECUTED,
    COVERAGE_RECOVERY_INCOMPLETE,
)


def _parse_d(s: str | None) -> date | None:
    if not s:
        return None
    try:
        return date.fromisoformat(str(s)[:10])
    except ValueError:
        return None


def entry_overlaps_job(
    entry: Mapping[str, Any],
    *,
    source: str,
    since: str,
    until: str,
) -> bool:
    if str(entry.get("site") or "") != source:
        return False
    e0, e1 = _parse_d(str(entry.get("since") or "")), _parse_d(str(entry.get("until") or ""))
    j0, j1 = _parse_d(since), _parse_d(until)
    if not all((e0, e1, j0, j1)):
        return False
    return e0 <= j1 and e1 >= j0


def filter_entries_for_job(
    entries: list[dict[str, Any]],
    *,
    source: str,
    since: str,
    until: str,
) -> list[dict[str, Any]]:
    return [
        e
        for e in entries
        if isinstance(e, dict) and entry_overlaps_job(e, source=source, since=since, until=until)
    ]


def cell_coverage_status(entry: Mapping[str, Any]) -> str:
    cov = str(entry.get("coverage_status") or "").strip()
    if cov:
        return cov
    status = str(entry.get("status") or "").strip()
    if status in {"", "skipped_resume", "skipped"}:
        return COVERAGE_NOT_EXECUTED
    if status == "error":
        return "failed_extraction"
    return COVERAGE_NOT_EXECUTED


_COVERAGE_PRIORITY: dict[str, int] = {
    "failed_extraction": 0,
    COVERAGE_RECOVERY_INCOMPLETE: 1,
    COVERAGE_DISCOVERY_INCOMPLETE: 2,
    "partial_window_coverage": 3,
    "partial_limit_reached": 3,
    "partial_current_period": 3,
    COVERAGE_NO_CANDIDATES: 4,
    "no_candidates_verified_under_routes": 4,
    COVERAGE_NOT_EXECUTED: 5,
    "evidence_missing": 6,
    COVERAGE_COMPLETE_ROUTES: 100,
}

SCOPE_VERIFIED_COMPLETE = "scope_verified_complete"

_COVERAGE_VERIFIED_ABSENCE = "no_candidates_verified_under_routes"

# Ausência observada (no_candidates_found) não é evidência terminal por si só.
_CELL_SCOPE_TERMINAL = frozenset(
    {
        COVERAGE_COMPLETE_ROUTES,
        _COVERAGE_VERIFIED_ABSENCE,
    }
)

TERMINAL_JOB_COVERAGE_STATES = frozenset(
    {
        COVERAGE_COMPLETE_ROUTES,
        SCOPE_VERIFIED_COMPLETE,
    }
)

# Cobertura da última tentativa — não resetar para pending em jobs reenfileirados.
QUEUED_JOB_COVERAGE_PRESERVE = frozenset(
    {
        COVERAGE_DISCOVERY_INCOMPLETE,
        COVERAGE_RECOVERY_INCOMPLETE,
        "partial_limit_reached",
        "partial_window_coverage",
        "partial_current_period",
        COVERAGE_NO_CANDIDATES,
        _COVERAGE_VERIFIED_ABSENCE,
        "failed_extraction",
        "discovery_failed",
        "evidence_missing",
        SCOPE_VERIFIED_COMPLETE,
        COVERAGE_COMPLETE_ROUTES,
    }
)


def coverage_state_blocks_requeue(coverage_state: str, *, operational_disposition: str = "") -> bool:
    """Cobertura ou disposição terminal — não reenfileirar por ausência de complete_for_defined_routes."""
    cov = str(coverage_state or "").strip()
    disp = str(operational_disposition or "").strip()
    if cov in TERMINAL_JOB_COVERAGE_STATES:
        return True
    return disp == "terminal_for_current_scope"


def _month_window_keys(entries: list[Mapping[str, Any]]) -> set[str]:
    keys: set[str] = set()
    for entry in entries:
        s0 = str(entry.get("since") or "")[:10]
        s1 = str(entry.get("until") or "")[:10]
        if s0 and s1:
            keys.add(f"{s0}:{s1}")
    return keys


def _calendar_month_keys(entries: list[Mapping[str, Any]]) -> set[str]:
    """Mês civil (YYYY-MM) — dois subintervalos no mesmo mês contam uma vez."""
    keys: set[str] = set()
    for entry in entries:
        month = str(entry.get("since") or "")[:7]
        if len(month) == 7 and month[4] == "-":
            keys.add(month)
    return keys


def _status_set(entries: list[Mapping[str, Any]]) -> set[str]:
    return {cell_coverage_status(e) for e in entries}


def consolidate_coverage_from_cells(entries: list[Mapping[str, Any]]) -> str:
    """Estado agregado = pior cobertura entre células verificadas (ordem determinística)."""
    if not entries:
        return "evidence_missing"
    statuses = sorted(
        {cell_coverage_status(e) for e in entries},
        key=lambda s: _COVERAGE_PRIORITY.get(s, 50),
    )
    if all(s == COVERAGE_COMPLETE_ROUTES for s in statuses):
        return COVERAGE_COMPLETE_ROUTES
    worst = statuses[0]
    if worst == COVERAGE_COMPLETE_ROUTES and len(statuses) > 1:
        return statuses[1]
    return worst


def consolidate_quarter_job_coverage(
    entries: list[Mapping[str, Any]],
    *,
    cells_expected: int | None,
    csv_persisted_in_window: int | None = None,
) -> str:
    """Cobertura agregada trimestral — exige um mês distinto por célula esperada."""
    if not entries:
        return "evidence_missing"
    month_keys = _calendar_month_keys(entries)
    expected = int(cells_expected or 0) or len(month_keys)
    months_present = len(month_keys)
    statuses = _status_set(entries)
    incomplete_months = months_present < expected

    if not incomplete_months:
        if statuses <= _CELL_SCOPE_TERMINAL and COVERAGE_COMPLETE_ROUTES in statuses:
            if statuses == {COVERAGE_COMPLETE_ROUTES}:
                return COVERAGE_COMPLETE_ROUTES
            return SCOPE_VERIFIED_COMPLETE
        if statuses <= {_COVERAGE_VERIFIED_ABSENCE}:
            return _COVERAGE_VERIFIED_ABSENCE
        if statuses <= {COVERAGE_NO_CANDIDATES}:
            return COVERAGE_DISCOVERY_INCOMPLETE

    base = consolidate_coverage_from_cells(entries)
    if incomplete_months:
        if base == COVERAGE_COMPLETE_ROUTES:
            return "partial_window_coverage"
        if base in {COVERAGE_NO_CANDIDATES, _COVERAGE_VERIFIED_ABSENCE} and (
            csv_persisted_in_window or 0
        ) > 0:
            if COVERAGE_RECOVERY_INCOMPLETE in statuses or COVERAGE_DISCOVERY_INCOMPLETE in statuses:
                return COVERAGE_RECOVERY_INCOMPLETE
            if (
                COVERAGE_COMPLETE_ROUTES in statuses
                and _COVERAGE_VERIFIED_ABSENCE in statuses
                and not incomplete_months
            ):
                return SCOPE_VERIFIED_COMPLETE
            return "partial_window_coverage"
        if months_present < expected and base not in {
            COVERAGE_RECOVERY_INCOMPLETE,
            COVERAGE_DISCOVERY_INCOMPLETE,
            "failed_extraction",
            "discovery_failed",
        }:
            return "partial_window_coverage"
    if base in {_COVERAGE_VERIFIED_ABSENCE, COVERAGE_NO_CANDIDATES} and (
        csv_persisted_in_window or 0
    ) > 0:
        if (
            COVERAGE_COMPLETE_ROUTES in statuses
            and _COVERAGE_VERIFIED_ABSENCE in statuses
            and not incomplete_months
            and COVERAGE_RECOVERY_INCOMPLETE not in statuses
        ):
            return SCOPE_VERIFIED_COMPLETE
        if COVERAGE_COMPLETE_ROUTES in statuses and COVERAGE_NO_CANDIDATES in statuses:
            return COVERAGE_DISCOVERY_INCOMPLETE
        if COVERAGE_COMPLETE_ROUTES in statuses and (
            COVERAGE_DISCOVERY_INCOMPLETE in statuses
            or COVERAGE_RECOVERY_INCOMPLETE in statuses
        ):
            return COVERAGE_RECOVERY_INCOMPLETE
    if (csv_persisted_in_window or 0) > 0 and base == COVERAGE_NO_CANDIDATES:
        if COVERAGE_COMPLETE_ROUTES in statuses:
            return COVERAGE_DISCOVERY_INCOMPLETE
    return base


def disposition_for_coverage(coverage_state: str) -> str:
    if coverage_state in {COVERAGE_COMPLETE_ROUTES, SCOPE_VERIFIED_COMPLETE}:
        return "terminal_for_current_scope"
    if coverage_state in {COVERAGE_NO_CANDIDATES, "no_candidates_verified_under_routes"}:
        return "needs_discovery_diagnosis"
    if coverage_state == COVERAGE_DISCOVERY_INCOMPLETE:
        return "needs_retry"
    if coverage_state == COVERAGE_RECOVERY_INCOMPLETE:
        return "needs_recovery"
    if coverage_state == "evidence_missing":
        return "awaiting_validation"
    if coverage_state == "partial_window_coverage":
        return "needs_retry"
    return "awaiting_validation"


def summarize_operational_with_state(
    entries: list[dict[str, Any]], *, cells_planned: int
) -> dict[str, Any]:
    """Extensão de summarize_operational com campo state derivado das células."""
    from modules.scrapers.cli.matrix_run import summarize_operational

    counts = summarize_operational(entries, cells_planned=cells_planned)
    scope_entries = [e for e in entries if isinstance(e, dict)]
    state = consolidate_coverage_from_cells(scope_entries)
    counts["state"] = state
    return counts


def validate_run_manifest(manifest: Mapping[str, Any], *, campaign_id: str, run_id: str) -> str | None:
    if not manifest:
        return "manifest_empty"
    if str(manifest.get("campaign_id") or "") != campaign_id:
        return "campaign_id_mismatch"
    manifest_run = str(manifest.get("run_id") or "").strip()
    if not manifest_run:
        return "run_id_missing"
    if manifest_run != run_id:
        return "run_id_mismatch"
    return None