#!/usr/bin/env python3
"""Backlog persistente de coleta histórica — orquestra collect_matrix."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from modules.scrapers import PROJECT_ROOT
from modules.scrapers.scripts.build_global_coverage_matrix import build_matrix

_TZ = ZoneInfo("America/Sao_Paulo")
_CAMPAIGN_YAML = PROJECT_ROOT / "configs/campaigns/sabesp_expansao_2026/campaign.yaml"
_JOURNALISTIC = {
    "g1_economia",
    "valor",
    "money_times",
    "infomoney",
    "exame",
    "agencia_brasil",
    "midia_ninja",
    "agencia_publica",
}
_STATES_NEED_WORK = {
    "not_executed",
    "discovery_incomplete",
    "recovery_incomplete",
    "partial_window_coverage",
    "candidates_none_eligible",
    "no_candidates_found",
}


def _quarter_label(year: int, month: int) -> str:
    q = (month - 1) // 3 + 1
    return f"{year}-Q{q}"


def _quarter_bounds(year: int, quarter: int) -> tuple[str, str]:
    from calendar import monthrange

    start_month = (quarter - 1) * 3 + 1
    end_month = start_month + 2
    start = date(year, start_month, 1)
    end = date(year, end_month, monthrange(year, end_month)[1])
    return start.isoformat(), end.isoformat()


def _default_backlog_path() -> Path:
    return PROJECT_ROOT / "docs/research_trail/historical_collection_backlog_b6.json"


def _now_iso() -> str:
    return datetime.now(_TZ).isoformat()


def generate_jobs(
    *,
    year: int | None,
    quarters: list[int] | None,
    sources: set[str] | None,
    priority_quarters: list[str],
) -> dict[str, Any]:
    matrix = build_matrix()
    cells = matrix.get("cells") or []
    groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for cell in cells:
        if cell.get("future_period"):
            continue
        src = str(cell.get("source") or "")
        if sources and src not in sources:
            continue
        y = int(cell.get("year") or 0)
        m = int(cell.get("month") or 0)
        if year is not None and y != year:
            continue
        ql = _quarter_label(y, m)
        if quarters is not None:
            qn = int(ql.split("-Q")[1])
            if qn not in quarters:
                continue
        state = str(cell.get("consolidated_state") or "")
        if state not in _STATES_NEED_WORK:
            continue
        groups.setdefault((src, ql), []).append(cell)

    jobs: list[dict[str, Any]] = []
    for (src, ql), group in sorted(groups.items()):
        y = int(ql.split("-")[0])
        qn = int(ql.split("Q")[1])
        since, until = _quarter_bounds(y, qn)
        stamp = datetime.now(_TZ).strftime("%Y%m%d")
        run_id = f"wave_b_backlog_{src}_{ql.lower().replace('-', '')}_{stamp}"
        pri = priority_quarters.index(ql) if ql in priority_quarters else 100
        jobs.append(
            {
                "job_id": f"{src}::{ql}",
                "campaign_id": "sabesp_expansao_2026",
                "source": src,
                "interval_label": ql,
                "since": since,
                "until": until,
                "run_id": run_id,
                "config": "configs/campaigns/sabesp_expansao_2026/campaign.yaml",
                "exit_mode": "lenient",
                "purpose": "journalistic_provisional"
                if src in _JOURNALISTIC
                else "institutional_provisional",
                "priority": pri,
                "state": "queued",
                "attempts": 0,
                "cells_targeted": len(group),
                "cell_states_before": sorted({c.get("consolidated_state") for c in group}),
                "log": None,
                "exit_code": None,
                "updated_at": _now_iso(),
            }
        )
    jobs.sort(key=lambda j: (j["priority"], j["source"]))
    payload = {
        "schema_version": "historical_collection_backlog_v1",
        "generated_at": _now_iso(),
        "matrix_hash": matrix.get("matrix_cells_content_sha256"),
        "jobs": jobs,
    }
    return payload


def _load_backlog(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {"schema_version": "historical_collection_backlog_v1", "jobs": []}
    return json.loads(path.read_text(encoding="utf-8"))


def _save_backlog(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def run_jobs(
    *,
    backlog_path: Path,
    max_jobs: int,
    dry_run: bool,
) -> int:
    data = _load_backlog(backlog_path)
    jobs: list[dict[str, Any]] = data.get("jobs") or []
    running = [j for j in jobs if j.get("state") == "running" and j.get("pid")]
    for j in running:
        pid = int(j["pid"])
        if not _pid_alive(pid):
            j["state"] = "interrupted"
            j["updated_at"] = _now_iso()
    started = 0
    for job in jobs:
        if started >= max_jobs:
            break
        if job.get("state") not in {"queued", "failed_retryable", "interrupted"}:
            continue
        cmd = [
            str(PROJECT_ROOT / "venv/bin/python"),
            "-m",
            "modules.scrapers.cli.collect_matrix",
            "--config",
            job["config"],
            "--run-id",
            job["run_id"],
            "--site",
            job["source"],
            "--since",
            job["since"],
            "--until",
            job["until"],
            "--exit-mode",
            job.get("exit_mode", "lenient"),
        ]
        log_path = (
            PROJECT_ROOT
            / "outputs/campaigns/sabesp_expansao_2026/scrape"
            / f"{job['run_id']}.backlog.log"
        )
        if dry_run:
            print("DRY-RUN", " ".join(cmd))
            job["state"] = "queued"
            continue
        log_path.parent.mkdir(parents=True, exist_ok=True)
        job["attempts"] = int(job.get("attempts") or 0) + 1
        job["state"] = "running"
        job["log"] = log_path.relative_to(PROJECT_ROOT).as_posix()
        job["started_at"] = _now_iso()
        with log_path.open("wb") as logf:
            proc = subprocess.Popen(
                cmd,
                cwd=str(PROJECT_ROOT),
                stdout=logf,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
        job["pid"] = proc.pid
        job["host"] = os.uname().nodename
        started += 1
        _save_backlog(backlog_path, data)
        proc.wait()
        job["exit_code"] = proc.returncode
        job["finished_at"] = _now_iso()
        job["pid"] = None
        if proc.returncode == 0:
            job["state"] = "completed"
        elif proc.returncode in {2, 3}:
            job["state"] = "failed_retryable"
        else:
            job["state"] = "failed_permanent"
        job["updated_at"] = _now_iso()
        _save_backlog(backlog_path, data)
    _save_backlog(backlog_path, data)
    summary = {
        k: sum(1 for j in jobs if j.get("state") == k)
        for k in (
            "queued",
            "running",
            "completed",
            "failed_retryable",
            "failed_permanent",
            "interrupted",
        )
    }
    print(json.dumps({"started": started, "states": summary}, indent=2))
    return 0


def status_backlog(backlog_path: Path) -> int:
    data = _load_backlog(backlog_path)
    jobs = data.get("jobs") or []
    by_state: dict[str, int] = {}
    for j in jobs:
        st = str(j.get("state") or "unknown")
        by_state[st] = by_state.get(st, 0) + 1
    active = [
        {
            "job_id": j["job_id"],
            "pid": j.get("pid"),
            "log": j.get("log"),
            "run_id": j.get("run_id"),
        }
        for j in jobs
        if j.get("state") == "running"
    ]
    print(json.dumps({"by_state": by_state, "running": active}, indent=2))
    return 0


def main() -> int:
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("generate")
    g.add_argument("--year", type=int, default=2023)
    g.add_argument("--quarters", type=int, nargs="*")
    g.add_argument("--out", type=Path, default=None)
    g.add_argument(
        "--priority",
        default="2023-Q2,2023-Q4,2023-Q1",
        help="Ordem de prioridade trimestral",
    )
    r = sub.add_parser("run")
    r.add_argument("--backlog", type=Path, default=None)
    r.add_argument("--max-jobs", type=int, default=1)
    r.add_argument("--dry-run", action="store_true")
    s = sub.add_parser("status")
    s.add_argument("--backlog", type=Path, default=None)
    args = p.parse_args()
    backlog_path = args.backlog if hasattr(args, "backlog") and args.backlog else _default_backlog_path()
    if args.cmd == "generate":
        pri = [x.strip() for x in args.priority.split(",") if x.strip()]
        payload = generate_jobs(
            year=args.year,
            quarters=args.quarters,
            sources=None,
            priority_quarters=pri,
        )
        out = args.out or backlog_path
        _save_backlog(out, payload)
        print(out)
        print(json.dumps({"jobs": len(payload["jobs"])}, indent=2))
        return 0
    if args.cmd == "run":
        return run_jobs(backlog_path=backlog_path, max_jobs=args.max_jobs, dry_run=args.dry_run)
    return status_backlog(backlog_path)


if __name__ == "__main__":
    raise SystemExit(main())