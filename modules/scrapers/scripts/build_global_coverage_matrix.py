#!/usr/bin/env python3
"""Matriz global de cobertura fonte×mês — campanha sabesp_expansao_2026."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
from calendar import monthrange
from datetime import date
from pathlib import Path
from typing import Any

from modules.scrapers import PROJECT_ROOT
from modules.scrapers.campaign.loader import load_campaign
from modules.scrapers.campaign.coverage_status import COVERAGE_COMPLETE_ROUTES

_CAMPAIGN_ID = "sabesp_expansao_2026"
_CAMPAIGN_YAML = PROJECT_ROOT / f"configs/campaigns/{_CAMPAIGN_ID}/campaign.yaml"


def _fix_windows(start: date, end: date) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    y, m = start.year, start.month
    today = date.today()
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


def _index_cell_artifacts(campaign) -> dict[tuple[str, str, str], list[dict[str, Any]]]:
    reports_root = PROJECT_ROOT / str(campaign.paths.get("scrape_reports"))
    idx: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    if not reports_root.is_dir():
        return idx
    for run_dir in reports_root.iterdir():
        if not run_dir.is_dir():
            continue
        run_id = run_dir.name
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
            if key in idx:
                continue
            try:
                data = json.loads(report.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                data = {}
            idx.setdefault(key, []).append(
                {
                    "run_id": run_id,
                    "entry": data,
                    "cell_report_exists": True,
                    "matrix_summary": (
                        summary_path.relative_to(PROJECT_ROOT).as_posix()
                        if summary_path.is_file()
                        else None
                    ),
                }
            )
    return idx


def _consolidate_cell(attempts: list[dict[str, Any]], *, future: bool) -> dict[str, Any]:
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
        score = (
            4
            if cov == COVERAGE_COMPLETE_ROUTES and status == "ok"
            else 3
            if status == "ok"
            else 2
            if status == "error"
            else 1
        )
        if best is None or score > best[0]:
            best = (score, att, cov, status)
    assert best is not None
    _, chosen, cov, status = best
    if cov == COVERAGE_COMPLETE_ROUTES and status == "ok":
        state = "complete_for_defined_routes"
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
        "runs": run_ids,
        "attempt_count": len(attempts),
        "last_status": status,
        "last_coverage_status": cov or None,
        "added_rows": (chosen.get("entry") or {}).get("added_rows"),
    }


def build_matrix() -> dict[str, Any]:
    campaign = load_campaign(_CAMPAIGN_YAML)
    defaults = campaign.run_defaults
    since = date.fromisoformat(str(defaults.get("since", "2022-05-02"))[:10])
    planned_end = date.fromisoformat(str(defaults.get("planned_end", "2026-12-31"))[:10])
    sites = list(campaign.sites)
    cell_index = _index_cell_artifacts(campaign)
    windows = _fix_windows(since, planned_end)
    cells: list[dict[str, Any]] = []
    summary_by_source: dict[str, dict[str, int]] = {}
    summary_by_year: dict[str, dict[str, int]] = {}

    for site in sites:
        summary_by_source.setdefault(site, {})
        for win in windows:
            key = (site, win["window_since"], win["window_until"])
            attempts = cell_index.get(key, [])
            consolidated = _consolidate_cell(attempts, future=bool(win["future_period"]))
            row = {
                "source": site,
                "year": win["year"],
                "month": win["month"],
                "window_since": win["window_since"],
                "window_until": win["window_until"],
                **consolidated,
                "physical_records_persisted": None,
                "eligible_records": None,
                "quarantine_records": None,
                "adapter_version": None,
                "rules_version": None,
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
        "period_planned_since": since.isoformat(),
        "period_planned_until": planned_end.isoformat(),
        "sources": sites,
        "nominal_cells": len(sites) * len(windows),
        "cells": cells,
        "summary_by_source": summary_by_source,
        "summary_by_year": summary_by_year,
        "evidence_manifest_sha256": None,
    }
    digest = hashlib.sha256(
        json.dumps(cells, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()
    payload["evidence_manifest_sha256"] = digest
    return payload


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--json-out",
        type=Path,
        default=PROJECT_ROOT / "docs/research_trail/global_coverage_matrix_b3_20261206.json",
    )
    parser.add_argument(
        "--csv-out",
        type=Path,
        default=PROJECT_ROOT / "docs/research_trail/global_coverage_matrix_b3_20261206.csv",
    )
    parser.add_argument(
        "--md-out",
        type=Path,
        default=PROJECT_ROOT / "docs/research_trail/global_coverage_report_b3_20261206.md",
    )
    args = parser.parse_args()
    payload = build_matrix()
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
        "# Matriz global de cobertura — Onda B.3",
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