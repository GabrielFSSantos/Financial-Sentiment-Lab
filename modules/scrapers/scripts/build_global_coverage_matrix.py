#!/usr/bin/env python3
"""Matriz global de cobertura fonte×mês — campanha sabesp_expansao_2026."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
from calendar import monthrange
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from modules.scrapers import PROJECT_ROOT
from modules.scrapers.campaign.loader import load_campaign, read_run_manifest
from modules.scrapers.campaign.coverage_status import COVERAGE_COMPLETE_ROUTES
from modules.scrapers.campaign.csv_run_audit import resolve_run_csv
from modules.scrapers.schema.csv import read_csv

_CAMPAIGN_ID = "sabesp_expansao_2026"
_CAMPAIGN_YAML = PROJECT_ROOT / f"configs/campaigns/{_CAMPAIGN_ID}/campaign.yaml"
_TZ = ZoneInfo("America/Sao_Paulo")


def _today_sp() -> date:
    return datetime.now(_TZ).date()


def _dates_overlap(s1: str, e1: str, s2: str, e2: str) -> bool:
    a0, a1 = date.fromisoformat(s1[:10]), date.fromisoformat(e1[:10])
    b0, b1 = date.fromisoformat(s2[:10]), date.fromisoformat(e2[:10])
    return a0 <= b1 and b0 <= a1


def _attempt_covers_window(since: str, until: str, win_since: str, win_until: str) -> bool:
    a0, a1 = date.fromisoformat(since[:10]), date.fromisoformat(until[:10])
    b0, b1 = date.fromisoformat(win_since[:10]), date.fromisoformat(win_until[:10])
    return a0 <= b0 and a1 >= b1


def _clip_interval(
    since: str, until: str, win_since: str, win_until: str
) -> tuple[date, date] | None:
    a0, a1 = date.fromisoformat(since[:10]), date.fromisoformat(until[:10])
    b0, b1 = date.fromisoformat(win_since[:10]), date.fromisoformat(win_until[:10])
    c0, c1 = max(a0, b0), min(a1, b1)
    if c0 > c1:
        return None
    return c0, c1


def _merge_date_intervals(intervals: list[tuple[date, date]]) -> list[tuple[date, date]]:
    if not intervals:
        return []
    sorted_iv = sorted(intervals, key=lambda x: x[0])
    merged: list[tuple[date, date]] = [sorted_iv[0]]
    for start, end in sorted_iv[1:]:
        last_start, last_end = merged[-1]
        if start <= last_end + timedelta(days=1):
            merged[-1] = (last_start, max(last_end, end))
        else:
            merged.append((start, end))
    return merged


def _union_covers_nominal_window(
    attempts: list[dict[str, Any]],
    *,
    win_since: str,
    win_until: str,
) -> bool:
    b0 = date.fromisoformat(win_since[:10])
    b1 = date.fromisoformat(win_until[:10])
    intervals: list[tuple[date, date]] = []
    for att in attempts:
        entry = att.get("entry") or {}
        if str(entry.get("status") or "") != "ok":
            continue
        if str(entry.get("coverage_status") or "") != COVERAGE_COMPLETE_ROUTES:
            continue
        since = str(entry.get("since") or "")
        until = str(entry.get("until") or "")
        if not since or not until:
            continue
        clipped = _clip_interval(since, until, win_since, win_until)
        if clipped:
            intervals.append(clipped)
    if not intervals:
        return False
    merged = _merge_date_intervals(intervals)
    return len(merged) == 1 and merged[0][0] <= b0 and merged[0][1] >= b1


def _run_recency_bonus(run_id: str) -> float:
    m = re.search(r"_(\d{8})$", str(run_id))
    if not m:
        return 0.0
    return int(m.group(1)) / 1e10


def _attempt_signature(run_id: str, entry: dict[str, Any]) -> tuple[str, str, str]:
    since = str(entry.get("since") or entry.get("window_since") or "")
    until = str(entry.get("until") or entry.get("window_until") or "")
    return run_id, since, until


def _fix_windows(
    start: date,
    end: date,
    *,
    today: date | None = None,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    y, m = start.year, start.month
    today = today or _today_sp()
    while (y, m) <= (end.year, end.month):
        last = monthrange(y, m)[1]
        w_start = date(y, m, 1)
        w_end = date(y, m, last)
        if w_end >= start and w_start <= end:
            s = max(w_start, start)
            e = min(w_end, end)
            future = w_start > today
            rows.append(
                {
                    "year": y,
                    "month": m,
                    "window_since": s.isoformat(),
                    "window_until": e.isoformat(),
                    "future_period": future,
                }
            )
        m += 1
        if m > 12:
            m = 1
            y += 1
    return rows


def _index_cell_artifacts(
    campaign,
    *,
    collection_round: str | None = None,
) -> dict[tuple[str, str, str], list[dict[str, Any]]]:
    reports_root = PROJECT_ROOT / str(campaign.paths.get("scrape_reports"))
    runs_root = PROJECT_ROOT / str(campaign.paths.get("runs_root"))
    idx: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    if not reports_root.is_dir():
        return idx
    for run_dir in reports_root.iterdir():
        if not run_dir.is_dir():
            continue
        run_id = run_dir.name
        if collection_round:
            run_manifest = read_run_manifest(runs_root / run_id)
            if not run_manifest or run_manifest.get("collection_round") != collection_round:
                continue
        summary_path = run_dir / "matrix_summary.json"
        summary: dict[str, Any] = {}
        if summary_path.is_file():
            try:
                summary = json.loads(summary_path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                summary = {}
        for entry in summary.get("entries") or []:
            if not isinstance(entry, dict):
                continue
            site = entry.get("site")
            since = entry.get("since")
            until = entry.get("until")
            if not all((site, since, until)):
                continue
            key = (str(site), str(since), str(until))
            cell_report = run_dir / f"{site}_{since}_{until}.json"
            row = {
                "run_id": run_id,
                "entry": entry,
                "cell_report_exists": cell_report.is_file(),
                "matrix_summary": summary_path.relative_to(PROJECT_ROOT).as_posix(),
            }
            idx.setdefault(key, []).append(row)
        for report in run_dir.glob("*.json"):
            if report.name == "matrix_summary.json":
                continue
            m = re.match(
                r"^(.+)_(\d{4}-\d{2}-\d{2})_(\d{4}-\d{2}-\d{2})$",
                report.stem,
            )
            if not m:
                continue
            site, since, until = m.group(1), m.group(2), m.group(3)
            key = (site, since, until)
            try:
                data = json.loads(report.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                data = {}
            row = {
                "run_id": run_id,
                "entry": data,
                "cell_report_exists": True,
                "matrix_summary": (
                    summary_path.relative_to(PROJECT_ROOT).as_posix()
                    if summary_path.is_file()
                    else None
                ),
            }
            sig = _attempt_signature(run_id, data)
            existing = idx.setdefault(key, [])
            if not any(_attempt_signature(a["run_id"], a.get("entry") or {}) == sig for a in existing):
                existing.append(row)
    return idx


def _attempts_for_cell(
    cell_index: dict[tuple[str, str, str], list[dict[str, Any]]],
    *,
    site: str,
    win_since: str,
    win_until: str,
) -> list[dict[str, Any]]:
    exact = cell_index.get((site, win_since, win_until), [])
    merged: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()
    for att in exact:
        sig = _attempt_signature(str(att["run_id"]), att.get("entry") or {})
        if sig not in seen:
            seen.add(sig)
            merged.append(att)
    for (s, since, until), attempts in cell_index.items():
        if s != site:
            continue
        if (site, win_since, win_until) == (s, since, until):
            continue
        if not _dates_overlap(since, until, win_since, win_until):
            continue
        for att in attempts:
            sig = _attempt_signature(str(att["run_id"]), att.get("entry") or {})
            if sig in seen:
                continue
            seen.add(sig)
            merged.append(att)
    return merged


def _consolidate_cell(
    attempts: list[dict[str, Any]],
    *,
    future: bool,
    win_since: str = "",
    win_until: str = "",
) -> dict[str, Any]:
    if future:
        return {
            "consolidated_state": "future_period",
            "runs": [],
            "attempt_count": 0,
        }
    if not attempts:
        return {
            "consolidated_state": "not_executed",
            "runs": [],
            "attempt_count": 0,
        }
    best = None
    for att in attempts:
        entry = att.get("entry") or {}
        cov = str(entry.get("coverage_status") or "")
        status = str(entry.get("status") or "")
        purpose = str(entry.get("purpose") or entry.get("run_purpose") or "")
        covers = False
        since = str(entry.get("since") or "")
        until = str(entry.get("until") or "")
        if since and until and att.get("_covers_nominal_window"):
            covers = bool(att["_covers_nominal_window"])
        score = (
            5
            if covers and cov == COVERAGE_COMPLETE_ROUTES and status == "ok"
            else 4
            if cov == COVERAGE_COMPLETE_ROUTES and status == "ok"
            else 3
            if status == "ok"
            else 2
            if status == "error"
            else 1
        )
        if purpose in {"journalistic_provisional", "institutional_cvm", "institutional_ri"}:
            score += 0.1
        score += _run_recency_bonus(str(att.get("run_id") or ""))
        if "resume" in str(att.get("run_id") or ""):
            score += 0.05
        if best is None or score > best[0]:
            best = (score, att, cov, status)
    assert best is not None
    _, chosen, cov, status = best
    covers_nominal = bool(chosen.get("_covers_nominal_window"))
    union_covers = (
        _union_covers_nominal_window(attempts, win_since=win_since, win_until=win_until)
        if win_since and win_until
        else False
    )
    if cov == COVERAGE_COMPLETE_ROUTES and status == "ok" and (covers_nominal or union_covers):
        state = "complete_for_defined_routes"
    elif cov == COVERAGE_COMPLETE_ROUTES and status == "ok":
        state = "partial_window_coverage"
    elif status == "error":
        state = "partial_failed_cells"
    elif cov:
        state = cov
    elif status == "ok":
        state = "evidence_missing"
    else:
        state = "not_executed"
    run_ids = sorted({str(a["run_id"]) for a in attempts})
    return {
        "consolidated_state": state,
        "preferred_run_id": chosen.get("run_id"),
        "preferred_attempt": chosen,
        "runs": run_ids,
        "attempt_count": len(attempts),
        "last_status": status,
        "last_coverage_status": cov or None,
        "added_rows": (chosen.get("entry") or {}).get("added_rows"),
        "union_interval_coverage": union_covers if win_since and win_until else None,
    }


CELL_METRICS_VERSION = "cell_manifest_metrics_v2"


def _run_csv_window_count(
    run_id: str,
    source: str,
    *,
    win_since: str,
    win_until: str,
    cache: dict[tuple[str, str], list[str] | None],
) -> int | None:
    """Linhas do CSV bruto do run com ``data`` na janela da célula (None se o CSV não existe)."""
    key = (run_id, source)
    if key not in cache:
        path = resolve_run_csv(campaign_id=_CAMPAIGN_ID, run_id=run_id, source=source)
        if not path.is_file():
            cache[key] = None
        else:
            try:
                cache[key] = [str(row.get("data") or "")[:10] for row in read_csv(path)]
            except Exception:  # noqa: BLE001 — CSV ilegível não vira contagem
                cache[key] = None
    dates = cache[key]
    if dates is None:
        return None
    return sum(1 for d in dates if d and win_since <= d <= win_until)


def _cell_manifest_metrics(
    chosen: dict[str, Any] | None,
    *,
    runs_root: Path,
    source: str = "",
    win_since: str = "",
    win_until: str = "",
    csv_cache: dict[tuple[str, str], list[str] | None] | None = None,
) -> dict[str, Any | None]:
    """Métricas só quando evidenciadas; nenhuma é inferida de outra.

    - ``physical_records_persisted``: linhas no CSV bruto do run dentro da janela da célula.
    - ``physical_records_added_by_attempt``: ``added_rows`` do relatório (incremento da tentativa).
    - ``urls_discovered``: ``hits_seen`` (descoberta; nunca registro persistido).
    - ``adapter_version`` / ``rules_version``: só se gravados no ``run_manifest``.
    """
    metrics: dict[str, Any | None] = {
        "cell_metrics_version": CELL_METRICS_VERSION,
        "physical_records_persisted": None,
        "physical_records_evidence": None,
        "physical_records_added_by_attempt": None,
        "urls_discovered": None,
        "eligible_records": None,
        "quarantine_records": None,
        "adapter_version": None,
        "rules_version": None,
        "campaign_revision": None,
        "collection_round": None,
        "config_sha256": None,
        "git_commit": None,
    }
    if not chosen:
        return metrics
    entry = chosen.get("entry") or {}
    run_meta = entry.get("run_meta") or {}
    added = entry.get("added_rows")
    if isinstance(added, int):
        metrics["physical_records_added_by_attempt"] = added
    hits = run_meta.get("hits_seen")
    if isinstance(hits, int):
        metrics["urls_discovered"] = hits
    run_id_for_csv = str(chosen.get("run_id") or "")
    if run_id_for_csv and source and win_since and win_until:
        counted = _run_csv_window_count(
            run_id_for_csv,
            source,
            win_since=win_since,
            win_until=win_until,
            cache=csv_cache if csv_cache is not None else {},
        )
        if counted is not None:
            metrics["physical_records_persisted"] = counted
            metrics["physical_records_evidence"] = "run_csv_window_count"
    eligible = run_meta.get("records_eligible")
    if isinstance(eligible, int):
        metrics["eligible_records"] = eligible
    recovery = run_meta.get("recovery_summary") or {}
    if isinstance(recovery, dict):
        for key in ("quarantine", "quarantine_records", "quarantine_count"):
            if key in recovery and isinstance(recovery[key], int):
                metrics["quarantine_records"] = int(recovery[key])
                break
    url_outcomes = entry.get("url_outcomes") or run_meta.get("url_outcomes")
    if metrics["quarantine_records"] is None and isinstance(url_outcomes, list):
        q = sum(
            1
            for row in url_outcomes
            if isinstance(row, dict) and row.get("quarantine") is True
        )
        if q:
            metrics["quarantine_records"] = q
    run_id = str(chosen.get("run_id") or "")
    manifest_path = runs_root / run_id / "run_manifest.json"
    if manifest_path.is_file():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            manifest = {}
        if not isinstance(manifest, dict):
            manifest = {}
        for key in ("campaign_revision", "collection_round", "config_sha256", "git_commit"):
            if manifest.get(key):
                metrics[key] = str(manifest[key])
        adapter_entry = (manifest.get("adapter_versions") or {}).get(source) if source else None
        if isinstance(adapter_entry, dict) and adapter_entry.get("adapter_version"):
            metrics["adapter_version"] = str(adapter_entry["adapter_version"])
        if manifest.get("acceptance_rules_version"):
            metrics["rules_version"] = str(manifest["acceptance_rules_version"])
    return metrics


def build_matrix(
    *,
    reference_today: date | None = None,
    collection_round: str | None = None,
) -> dict[str, Any]:
    campaign = load_campaign(_CAMPAIGN_YAML)
    defaults = campaign.run_defaults
    since = date.fromisoformat(str(defaults.get("since", "2022-05-02"))[:10])
    planned_end = date.fromisoformat(str(defaults.get("planned_end", "2026-12-31"))[:10])
    sites = list(campaign.sites)
    cell_index = _index_cell_artifacts(campaign, collection_round=collection_round)
    runs_root = PROJECT_ROOT / str(campaign.paths.get("runs_root"))
    windows = _fix_windows(since, planned_end, today=reference_today)
    cells: list[dict[str, Any]] = []
    summary_by_source: dict[str, dict[str, int]] = {}
    summary_by_year: dict[str, dict[str, int]] = {}
    csv_cache: dict[tuple[str, str], list[str] | None] = {}

    for site in sites:
        summary_by_source.setdefault(site, {})
        for win in windows:
            win_since = str(win["window_since"])
            win_until = str(win["window_until"])
            attempts = _attempts_for_cell(
                cell_index, site=site, win_since=win_since, win_until=win_until
            )
            for att in attempts:
                entry = att.get("entry") or {}
                s = str(entry.get("since") or "")
                u = str(entry.get("until") or "")
                att["_covers_nominal_window"] = (
                    _attempt_covers_window(s, u, win_since, win_until) if s and u else False
                )
            consolidated = _consolidate_cell(
                attempts,
                future=bool(win["future_period"]),
                win_since=win_since,
                win_until=win_until,
            )
            chosen_attempt = consolidated.pop("preferred_attempt", None)
            manifest_metrics = _cell_manifest_metrics(
                chosen_attempt if isinstance(chosen_attempt, dict) else None,
                runs_root=runs_root,
                source=site,
                win_since=win_since,
                win_until=win_until,
                csv_cache=csv_cache,
            )
            row = {
                "source": site,
                "year": win["year"],
                "month": win["month"],
                "window_since": win["window_since"],
                "window_until": win["window_until"],
                **consolidated,
                **manifest_metrics,
            }
            cells.append(row)
            st = str(row["consolidated_state"])
            summary_by_source[site][st] = summary_by_source[site].get(st, 0) + 1
            ykey = str(win["year"])
            summary_by_year.setdefault(ykey, {})
            summary_by_year[ykey][st] = summary_by_year[ykey].get(st, 0) + 1

    payload = {
        "schema_version": "global_coverage_matrix_v1",
        "campaign_id": _CAMPAIGN_ID,
        "collection_round": collection_round,
        "period_planned_since": since.isoformat(),
        "period_planned_until": planned_end.isoformat(),
        "sources": sites,
        "nominal_cells": len(sites) * len(windows),
        "cells": cells,
        "summary_by_source": summary_by_source,
        "summary_by_year": summary_by_year,
        "matrix_cells_content_sha256": None,
        "evidence_manifest_sha256": None,
    }
    cells_digest = hashlib.sha256(
        json.dumps(cells, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()
    payload["matrix_cells_content_sha256"] = cells_digest
    evidence_files: list[dict[str, str]] = []
    campaign = load_campaign(_CAMPAIGN_YAML)
    reports_root = PROJECT_ROOT / str(campaign.paths.get("scrape_reports"))
    runs_root = PROJECT_ROOT / str(campaign.paths.get("runs_root"))
    if reports_root.is_dir():
        for summary in sorted(reports_root.glob("*/matrix_summary.json")):
            run_id = summary.parent.name
            if collection_round:
                run_manifest = read_run_manifest(runs_root / run_id)
                if not run_manifest or run_manifest.get("collection_round") != collection_round:
                    continue
            rel = summary.relative_to(PROJECT_ROOT).as_posix()
            evidence_files.append({"path": rel, "sha256": hashlib.sha256(summary.read_bytes()).hexdigest()})
    payload["evidence_manifest_sha256"] = hashlib.sha256(
        json.dumps(evidence_files, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()
    payload["evidence_files"] = evidence_files
    return payload


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--json-out",
        type=Path,
        default=PROJECT_ROOT / "docs/research_trail/global_coverage_matrix_b4_20261207.json",
    )
    parser.add_argument(
        "--csv-out",
        type=Path,
        default=PROJECT_ROOT / "docs/research_trail/global_coverage_matrix_b4_20261207.csv",
    )
    parser.add_argument(
        "--md-out",
        type=Path,
        default=PROJECT_ROOT / "docs/research_trail/global_coverage_report_b4_20261207.md",
    )
    parser.add_argument(
        "--wave-label",
        default="B.4",
        help="Rótulo do relatório Markdown (ex.: B.3, B.4).",
    )
    parser.add_argument(
        "--collection-round",
        default=None,
        help="Filtrar apenas runs com collection_round no run_manifest.",
    )
    args = parser.parse_args()
    payload = build_matrix(collection_round=args.collection_round)
    args.json_out.parent.mkdir(parents=True, exist_ok=True)
    args.json_out.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    fields = [
        "source",
        "year",
        "month",
        "window_since",
        "window_until",
        "consolidated_state",
        "attempt_count",
        "preferred_run_id",
    ]
    with args.csv_out.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in payload["cells"]:
            writer.writerow(row)

    lines = [
        f"# Matriz global de cobertura — Onda {args.wave_label}",
        "",
        f"- Células nominais: **{payload['nominal_cells']}**",
        f"- Campanha: `{payload['campaign_id']}`",
        f"- Período planejado: {payload['period_planned_since']} → {payload['period_planned_until']}",
        "",
        "## Resumo por fonte (estados consolidados)",
        "",
    ]
    for source, counts in sorted(payload["summary_by_source"].items()):
        lines.append(f"### `{source}`")
        for st, n in sorted(counts.items()):
            lines.append(f"- {st}: {n}")
        lines.append("")
    args.md_out.write_text("\n".join(lines), encoding="utf-8")
    print(args.json_out)
    print(json.dumps({"nominal_cells": payload["nominal_cells"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())