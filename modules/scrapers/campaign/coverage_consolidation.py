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


def consolidate_coverage_from_cells(entries: list[Mapping[str, Any]]) -> str:
    """Estado agregado = pior cobertura entre células verificadas."""
    if not entries:
        return "evidence_missing"
    statuses = [cell_coverage_status(e) for e in entries]
    if all(s == COVERAGE_COMPLETE_ROUTES for s in statuses):
        return COVERAGE_COMPLETE_ROUTES
    if any(s == COVERAGE_DISCOVERY_INCOMPLETE for s in statuses):
        return COVERAGE_DISCOVERY_INCOMPLETE
    if any(s == COVERAGE_RECOVERY_INCOMPLETE for s in statuses):
        return COVERAGE_RECOVERY_INCOMPLETE
    if all(s == COVERAGE_NO_CANDIDATES for s in statuses):
        return "no_candidates_verified_under_routes"
    if any(s == COVERAGE_NO_CANDIDATES for s in statuses):
        return COVERAGE_DISCOVERY_INCOMPLETE
    if any(s in {"partial_window_coverage", "partial_limit_reached", "partial_current_period"} for s in statuses):
        return "partial_window_coverage"
    if any(s == "failed_extraction" for s in statuses):
        return COVERAGE_RECOVERY_INCOMPLETE
    return statuses[0] if statuses else "evidence_missing"


def disposition_for_coverage(coverage_state: str) -> str:
    if coverage_state == COVERAGE_COMPLETE_ROUTES:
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
    if str(manifest.get("run_id") or "") not in {"", run_id} and str(manifest.get("run_id")) != run_id:
        return "run_id_mismatch"
    return None