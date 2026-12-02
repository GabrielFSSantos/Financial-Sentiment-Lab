"""Validação operacional da matriz de recoleta (DR-034)."""

from __future__ import annotations

import hashlib
import json
from calendar import monthrange
from collections import defaultdict
from datetime import date
from pathlib import Path
from typing import Any

import yaml

from modules.datasets.corpus_quality import read_csv_dicts
from modules.scrapers import PROJECT_ROOT
from modules.scrapers.cli.matrix_run import _read_lock_meta, load_completed_cells, pid_alive


def _month_windows(start: date, end: date) -> list[tuple[str, str]]:
    windows: list[tuple[str, str]] = []
    y, m = start.year, start.month
    while (y, m) <= (end.year, end.month):
        last = monthrange(y, m)[1]
        w_start = date(y, m, 1)
        w_end = date(y, m, last)
        if w_end >= start and w_start <= end:
            s = max(w_start, start)
            e = min(w_end, end)
            windows.append((s.isoformat(), e.isoformat()))
        m += 1
        if m > 12:
            m = 1
            y += 1
    return windows


def _load_campaign(campaign_id: str) -> dict[str, Any]:
    path = PROJECT_ROOT / "configs/campaigns" / campaign_id / "campaign.yaml"
    if not path.is_file():
        raise FileNotFoundError(f"campanha ausente: {path}")
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _attempts_last_status(attempts_path: Path) -> dict[tuple[str, str, str], dict[str, Any]]:
    last: dict[tuple[str, str, str], dict[str, Any]] = {}
    if not attempts_path.is_file():
        return last
    for line in attempts_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            continue
        key = (str(entry.get("site", "")), str(entry.get("since", "")), str(entry.get("until", "")))
        if not all(key):
            continue
        last[key] = entry
    return last


def validate_matrix_run(
    *,
    campaign_id: str,
    run_id: str,
) -> dict[str, Any]:
    campaign = _load_campaign(campaign_id)
    defaults = campaign.get("run_defaults") or {}
    since = str(defaults.get("since", "2022-05-02"))
    until = str(defaults.get("until", "2024-04-30"))
    sites = list(campaign.get("sites") or [])
    runs_rel = str((campaign.get("paths") or {}).get("runs_root", ""))
    reports_rel = str((campaign.get("paths") or {}).get("scrape_reports", ""))
    run_root = PROJECT_ROOT / runs_rel / run_id if runs_rel else default_run_root(campaign_id, run_id)
    reports_dir = PROJECT_ROOT / reports_rel / run_id
    attempts_path = run_root / "attempts.jsonl"
    summary_path = reports_dir / "matrix_summary.json"

    windows = _month_windows(date.fromisoformat(since), date.fromisoformat(until))
    expected_cells = {(site, s, e) for site in sites for s, e in windows}

    lock_meta = _read_lock_meta(run_root / ".run.lock")
    lock_pid = int(lock_meta.get("pid", 0))
    matrix_active = bool(lock_pid and pid_alive(lock_pid))

    last = _attempts_last_status(attempts_path)
    ok_cells = {k for k, v in last.items() if v.get("status") == "ok"}
    missing = sorted(expected_cells - ok_cells)
    extra = sorted(ok_cells - expected_cells)

    by_site: dict[str, dict[str, int]] = defaultdict(lambda: {"cells": 0, "added_rows": 0})
    nov_dec_2022 = 0
    for (site, s, u), entry in last.items():
        if entry.get("status") != "ok":
            continue
        added = int(entry.get("added_rows", 0) or 0)
        by_site[site]["cells"] += 1
        by_site[site]["added_rows"] += added
        if s.startswith("2022-11") or s.startswith("2022-12"):
            nov_dec_2022 += added

    completed_with_reports = load_completed_cells(
        attempts_path,
        reports_dir=reports_dir if reports_dir.is_dir() else None,
        require_cell_reports=reports_dir.is_dir(),
    )
    report_files = list(reports_dir.glob("*.json")) if reports_dir.is_dir() else []
    raw_csvs = list((run_root / "raw").glob("*.csv")) if (run_root / "raw").is_dir() else []

    raw_rows = 0
    raw_sha: dict[str, str] = {}
    for csv_path in raw_csvs:
        rows = read_csv_dicts(csv_path)
        raw_rows += len(rows)
        raw_sha[csv_path.name] = _sha256_file(csv_path)

    summary: dict[str, Any] | None = None
    summary_sha = ""
    if summary_path.is_file():
        summary = json.loads(summary_path.read_text(encoding="utf-8"))
        summary_sha = _sha256_file(summary_path)

    matrix_complete = (
        not matrix_active
        and len(missing) == 0
        and len(ok_cells) == len(expected_cells)
        and len(completed_with_reports) >= len(expected_cells)
    )

    return {
        "campaign_id": campaign_id,
        "run_id": run_id,
        "run_root": str(run_root),
        "reports_dir": str(reports_dir),
        "matrix_active": matrix_active,
        "lock_pid": lock_pid if matrix_active else None,
        "expected_sites": sites,
        "expected_windows": len(windows),
        "expected_cells": len(expected_cells),
        "attempts_lines": sum(1 for _ in attempts_path.open(encoding="utf-8")) if attempts_path.is_file() else 0,
        "distinct_cells_in_log": len(last),
        "cells_ok": len(ok_cells),
        "cells_ok_with_reports": len(completed_with_reports),
        "missing_cells": [{"site": m[0], "since": m[1], "until": m[2]} for m in missing[:20]],
        "missing_cells_count": len(missing),
        "extra_cells_count": len(extra),
        "by_site_added_rows": dict(sorted(by_site.items())),
        "total_added_rows": sum(v["added_rows"] for v in by_site.values()),
        "nov_dec_2022_added_rows": nov_dec_2022,
        "n_report_json_files": len(report_files),
        "raw_csv_files": [p.name for p in raw_csvs],
        "raw_row_count": raw_rows,
        "raw_csv_sha256": raw_sha,
        "matrix_summary_path": str(summary_path),
        "matrix_summary_sha256": summary_sha,
        "matrix_summary_cells": (summary or {}).get("cells"),
        "matrix_complete": matrix_complete,
    }


def default_run_root(campaign_id: str, run_id: str) -> Path:
    return PROJECT_ROOT / "data/campaigns" / campaign_id / "scrapers/runs" / run_id