"""Evidência de célula da matriz para linhas jornalísticas no P8."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

from modules.scrapers import PROJECT_ROOT
from modules.scrapers.schema.csv import normalize_url

_CACHE: dict[str, list[dict[str, Any]]] = {}
_ATTEMPT_CACHE: dict[str, dict[str, dict[str, Any]]] = {}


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


def load_url_attempt_index(*, campaign_id: str, run_id: str) -> dict[str, dict[str, Any]]:
    key = f"{campaign_id}::{run_id}"
    if key in _ATTEMPT_CACHE:
        return _ATTEMPT_CACHE[key]
    by_record: dict[str, dict[str, Any]] = {}
    run_root = PROJECT_ROOT / f"data/campaigns/{campaign_id}/scrapers/runs/{run_id}"
    attempts_dir = run_root / "url_attempts"
    if attempts_dir.is_dir():
        for path in sorted(attempts_dir.glob("*.jsonl")):
            for line in path.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line:
                    continue
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if not isinstance(row, dict):
                    continue
                rid = str(row.get("record_id") or "").strip()
                url_key = normalize_url(str(row.get("url") or ""))
                if rid:
                    record_key = f"id:{rid}"
                    prev = by_record.get(record_key)
                    if prev and (
                        prev.get("outcome") != row.get("outcome")
                        or prev.get("text_sha256") != row.get("text_sha256")
                    ):
                        row = {**row, "supersedes": prev.get("attempt_id"), "attempt_conflict": True}
                    by_record[record_key] = row
                if url_key:
                    ukey = f"url:{url_key}"
                    prev_u = by_record.get(ukey)
                    if prev_u and prev_u.get("record_id") != rid:
                        row_u = {**row, "url_binding_conflict": True}
                        by_record[ukey] = row_u
                    else:
                        by_record[ukey] = row
    _ATTEMPT_CACHE[key] = by_record
    return by_record


def lookup_url_attempt(
    *,
    campaign_id: str,
    run_id: str,
    record_id: str | None,
    url: str | None,
) -> dict[str, Any] | None:
    idx = load_url_attempt_index(campaign_id=campaign_id, run_id=run_id)
    if record_id and f"id:{record_id}" in idx:
        return idx[f"id:{record_id}"]
    url_key = normalize_url(url or "")
    if url_key and f"url:{url_key}" in idx:
        return idx[f"url:{url_key}"]
    return None


def structural_status_for_journalistic_row(
    *,
    campaign_id: str,
    run_id: str,
    source: str,
    row_date_raw: str,
    body: str,
    record_id: str | None = None,
    url: str | None = None,
) -> tuple[str, str | None]:
    """Retorna (structural, link_method)."""
    row_d = _parse_row_date(row_date_raw)
    if not body.strip():
        return "empty_body", None
    attempt = lookup_url_attempt(
        campaign_id=campaign_id,
        run_id=run_id,
        record_id=record_id,
        url=url,
    )
    if attempt:
        if attempt.get("attempt_conflict") or attempt.get("url_binding_conflict"):
            return "journalistic_provisional_unverified_window", "url_attempt_binding_conflict"
        outcome = str(attempt.get("outcome") or "")
        att_rid = str(attempt.get("record_id") or "").strip()
        if record_id and att_rid and att_rid != record_id:
            return "journalistic_provisional_unverified_window", "url_attempt_record_id_mismatch"
        if outcome == "eligible":
            from modules.scrapers.benchmark.cvm_sidecar_evidence import text_sha256_from_body

            body_sha = text_sha256_from_body(body)
            att_sha = str(attempt.get("text_sha256") or "").strip()
            if att_sha and att_sha != body_sha:
                return (
                    "journalistic_provisional_unverified_window",
                    "url_attempt_text_sha256_mismatch",
                )
            return "journalistic_window_evidence_ok", "url_outcome_eligible"
        if outcome in {"title_only", "body_missing", "partial_body", "shell_no_content", "quality_rejected"}:
            return "journalistic_provisional_unverified_window", f"url_outcome_{outcome}"
        if outcome:
            return "journalistic_provisional_unverified_window", f"url_outcome_{outcome}"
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
        return "journalistic_provisional_unverified_window", "cell_only_insufficient_individual"
    if status == "ok" and outcome == "eligible":
        return "journalistic_provisional_unverified_window", "discovery_failed_flag"
    if status == "ok":
        return "journalistic_provisional_unverified_window", f"cell_outcome_{outcome or 'unknown'}"
    return "journalistic_provisional_unverified_window", f"cell_status_{status or 'unknown'}"