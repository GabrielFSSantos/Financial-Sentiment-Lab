"""Evidência de célula da matriz para linhas jornalísticas no P8."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

from modules.scrapers import PROJECT_ROOT

_CACHE: dict[str, list[dict[str, Any]]] = {}


def _parse_row_date(raw: str) -> date | None:
    text = (raw or "").strip()[:10]
    if len(text) < 10:
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def load_run_cell_evidence(*, campaign_id: str, run_id: str) -> list[dict[str, Any]]:
    key = f"{campaign_id}::{run_id}"
    if key in _CACHE:
        return _CACHE[key]
    rows: list[dict[str, Any]] = []
    run_root = PROJECT_ROOT / f"data/campaigns/{campaign_id}/scrapers/runs/{run_id}"
    attempts = run_root / "attempts.jsonl"
    if attempts.is_file():
        for line in attempts.open(encoding="utf-8"):
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(row, dict):
                rows.append(row)
    reports = PROJECT_ROOT / f"outputs/campaigns/{campaign_id}/scrape/{run_id}"
    if reports.is_dir():
        for path in sorted(reports.glob("*.json")):
            if path.name == "matrix_summary.json":
                continue
            try:
                row = json.loads(path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                continue
            if not isinstance(row, dict):
                continue
            sig = (row.get("site"), row.get("since"), row.get("until"))
            if sig[0] and not any(
                r.get("site") == sig[0] and r.get("since") == sig[1] and r.get("until") == sig[2]
                for r in rows
            ):
                rows.append(row)
    _CACHE[key] = rows
    return rows


def structural_status_for_journalistic_row(
    *,
    campaign_id: str,
    run_id: str,
    source: str,
    row_date_raw: str,
    body: str,
) -> tuple[str, str | None]:
    """Retorna (structural, link_method)."""
    row_d = _parse_row_date(row_date_raw)
    if not body.strip():
        return "empty_body", None
    cells = load_run_cell_evidence(campaign_id=campaign_id, run_id=run_id)
    matched: dict[str, Any] | None = None
    for cell in cells:
        if str(cell.get("site") or "") != source:
            continue
        since = str(cell.get("since") or "")[:10]
        until = str(cell.get("until") or "")[:10]
        if not since or not until or row_d is None:
            continue
        try:
            c0, c1 = date.fromisoformat(since), date.fromisoformat(until)
        except ValueError:
            continue
        if c0 <= row_d <= c1:
            matched = cell
            break
    if matched is None:
        return "journalistic_provisional_unverified_window", "no_matching_cell_evidence"
    status = str(matched.get("status") or "")
    meta = matched.get("run_meta") or {}
    outcome = str(meta.get("outcome") or "")
    discovery = meta.get("discovery") or {}
    discovery_failed = bool(discovery.get("discovery_failed"))
    if status == "ok" and outcome == "eligible" and not discovery_failed:
        return "journalistic_window_evidence_ok", "run_cell_eligible"
    if status == "ok" and outcome == "eligible":
        return "journalistic_provisional_unverified_window", "discovery_failed_flag"
    if status == "ok":
        return "journalistic_provisional_unverified_window", f"cell_outcome_{outcome or 'unknown'}"
    return "journalistic_provisional_unverified_window", f"cell_status_{status or 'unknown'}"