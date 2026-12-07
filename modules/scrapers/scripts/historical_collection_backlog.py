#!/usr/bin/env python3
"""Backlog persistente de coleta histórica — orquestra collect_matrix."""

from __future__ import annotations

import argparse
import csv
import errno
import json
import os
import re
import shutil
import subprocess
import uuid
from calendar import monthrange
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path
from typing import Any, Iterator
from zoneinfo import ZoneInfo

from modules.scrapers import PROJECT_ROOT
from modules.scrapers.campaign.csv_run_audit import resolve_run_csv
from modules.scrapers.schema.csv import read_csv
from modules.scrapers.scripts.build_global_coverage_matrix import build_matrix

_MAX_ATTEMPTS_PER_JOB = 5

_TZ = ZoneInfo("America/Sao_Paulo")
_CAMPAIGN_ID = "sabesp_expansao_2026"
_CAMPAIGN_YAML = PROJECT_ROOT / f"configs/campaigns/sabesp_expansao_2026/campaign.yaml"
_SNAPSHOT_B6 = PROJECT_ROOT / "docs/research_trail/historical_collection_backlog_b6.json"
_OPERATIONAL = (
    PROJECT_ROOT / f"data/campaigns/{_CAMPAIGN_ID}/operational/historical_collection_backlog.json"
)
_LOCK = _OPERATIONAL.parent / "historical_collection_backlog.lock"

_JOURNALISTIC = frozenset(
    {
        "g1_economia",
        "valor",
        "money_times",
        "infomoney",
        "exame",
        "agencia_brasil",
        "midia_ninja",
        "agencia_publica",
    }
)
_STATES_NEED_WORK = frozenset(
    {
        "not_executed",
        "discovery_incomplete",
        "recovery_incomplete",
        "partial_window_coverage",
        "candidates_none_eligible",
        "no_candidates_found",
    }
)
_SOURCE_PRIORITY: dict[str, int] = {
    "infomoney": 10,
    "money_times": 11,
    "exame": 12,
    "cvm_ipe": 20,
    "sabesp_ri": 21,
    "sabesp_noticias": 25,
    "arsesp": 30,
    "cetesb": 31,
    "mp_sp": 32,
    "g1_economia": 50,
    "valor": 51,
    "midia_ninja": 60,
    "agencia_brasil": 90,
    "agencia_publica": 91,
}
_CAMPAIGN_SINCE = date(2022, 5, 2)
_CAMPAIGN_PLANNED_END = date(2026, 12, 31)


def _today() -> date:
    return datetime.now(_TZ).date()


def _now_iso() -> str:
    return datetime.now(_TZ).isoformat()


def _hostname() -> str:
    return os.uname().nodename


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _campaign_effective_until() -> date:
    today = _today()
    end = min(_CAMPAIGN_PLANNED_END, today)
    return end


def clip_window_to_campaign(since: str, until: str) -> tuple[str, str] | None:
    try:
        s, u = date.fromisoformat(since[:10]), date.fromisoformat(until[:10])
    except ValueError:
        return None
    eff_end = _campaign_effective_until()
    c0 = max(s, _CAMPAIGN_SINCE)
    c1 = min(u, eff_end)
    if c0 > c1:
        return None
    return c0.isoformat(), c1.isoformat()


def _quarter_label(year: int, month: int) -> str:
    return f"{year}-Q{(month - 1) // 3 + 1}"


def _quarter_bounds(year: int, quarter: int) -> tuple[str, str]:
    start_month = (quarter - 1) * 3 + 1
    end_month = start_month + 2
    start = date(year, start_month, 1)
    end = date(year, end_month, monthrange(year, end_month)[1])
    clipped = clip_window_to_campaign(start.isoformat(), end.isoformat())
    if not clipped:
        return start.isoformat(), end.isoformat()
    return clipped


def _default_backlog_path() -> Path:
    return _OPERATIONAL


def logical_csv_record_count(run_id: str, source: str) -> int | None:
    path = resolve_run_csv(campaign_id=_CAMPAIGN_ID, run_id=run_id, source=source)
    if not path.is_file():
        return None
    try:
        return len(read_csv(path))
    except (csv.Error, UnicodeDecodeError, OSError):
        return None


def assess_run_coverage(
    *,
    run_id: str,
    source: str,
    since: str,
    until: str,
    exit_code: int | None,
) -> dict[str, str]:
    """Separa execução de cobertura com base em evidências da run."""
    reports = PROJECT_ROOT / f"outputs/campaigns/{_CAMPAIGN_ID}/scrape/{run_id}"
    summary_path = reports / "matrix_summary.json"
    manifest = (
        PROJECT_ROOT
        / f"data/campaigns/{_CAMPAIGN_ID}/scrapers/runs/{run_id}/run_manifest.json"
    )

    if exit_code is not None and exit_code != 0:
        return {
            "coverage_state": "evidence_missing",
            "operational_disposition": "needs_retry" if exit_code in {2, 3} else "blocked",
        }
    if not summary_path.is_file() or not manifest.is_file():
        return {
            "coverage_state": "evidence_missing",
            "operational_disposition": "awaiting_validation",
        }

    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    op = summary.get("operational") or {}
    op_state = str(op.get("state") or "").strip()
    entries = [
        e
        for e in summary.get("entries") or []
        if isinstance(e, dict) and str(e.get("site")) == source
    ]
    if not entries:
        return {
            "coverage_state": "evidence_missing",
            "operational_disposition": "awaiting_validation",
        }

    cov_counts: dict[str, int] = {}
    added = 0
    for e in entries:
        cov = str(e.get("coverage_status") or op_state or "unknown")
        cov_counts[cov] = cov_counts.get(cov, 0) + 1
        added += int(e.get("added_rows") or 0)

    manifest_data: dict[str, Any] = {}
    try:
        manifest_data = json.loads(manifest.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        manifest_data = {}
    if str(manifest_data.get("campaign_id") or "") not in {"", _CAMPAIGN_ID}:
        return {
            "coverage_state": "evidence_missing",
            "operational_disposition": "awaiting_validation",
        }

    rows = logical_csv_record_count(run_id, source)
    if rows is None:
        rows = added

    if op_state == "complete_for_defined_routes":
        cov = "complete_for_defined_routes"
        disp = "terminal_for_current_scope"
    elif op_state in _STATES_NEED_WORK:
        cov = op_state
        disp = (
            "needs_discovery_diagnosis"
            if op_state in {"no_candidates_found", "discovery_incomplete"}
            else "needs_recovery"
            if op_state == "recovery_incomplete"
            else "needs_retry"
        )
    elif all(int(e.get("added_rows") or 0) == 0 for e in entries):
        if cov_counts.get("no_candidates_found", 0) == len(entries):
            cov = "no_candidates_verified_under_routes"
            disp = "needs_discovery_diagnosis"
        else:
            cov = "no_candidates_unverified"
            disp = "awaiting_validation"
    elif rows and rows > 0:
        cov = "partial_window_coverage" if len(entries) < 3 else "discovery_incomplete"
        if op_state:
            cov = op_state
        disp = "awaiting_validation" if cov == "complete_for_defined_routes" else "needs_retry"
    else:
        cov = str(max(cov_counts, key=cov_counts.get)) if cov_counts else "evidence_missing"
        disp = "awaiting_validation"

    if cov == "no_candidates_found":
        cov = "no_candidates_verified_under_routes"
        disp = "needs_discovery_diagnosis"

    return {"coverage_state": cov, "operational_disposition": disp}


def _normalize_job(raw: dict[str, Any]) -> dict[str, Any]:
    job = dict(raw)
    if "execution_state" not in job and "state" in job:
        legacy = str(job.get("state") or "")
        if legacy == "completed":
            job["execution_state"] = "exited"
        elif legacy == "running":
            job["execution_state"] = "running"
        elif legacy in {"failed_retryable", "interrupted"}:
            job["execution_state"] = "failed" if legacy == "failed_retryable" else "interrupted"
        elif legacy == "failed_permanent":
            job["execution_state"] = "failed"
        else:
            job["execution_state"] = legacy if legacy in {"queued", "cancelled"} else "queued"
    job.setdefault("coverage_state", "pending")
    job.setdefault("operational_disposition", "needs_retry")
    job.setdefault("attempt_history", [])
    if job.get("run_id") and job["execution_state"] == "exited" and job.get("coverage_state") == "pending":
        cov = assess_run_coverage(
            run_id=str(job["run_id"]),
            source=str(job["source"]),
            since=str(job["since"]),
            until=str(job["until"]),
            exit_code=job.get("exit_code"),
        )
        job.update(cov)
    pri = int(job.get("priority", 100))
    src_pri = _SOURCE_PRIORITY.get(str(job.get("source")), 80)
    job["sort_key"] = (pri, src_pri, str(job.get("source")))
    return job


def _load_backlog(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {"schema_version": "historical_collection_backlog_v2", "jobs": []}
    data = json.loads(path.read_text(encoding="utf-8"))
    jobs = [_normalize_job(j) for j in data.get("jobs") or []]
    data["jobs"] = jobs
    return data


def _validate_backlog(data: dict[str, Any]) -> list[str]:
    errs: list[str] = []
    if "jobs" not in data or not isinstance(data["jobs"], list):
        errs.append("jobs ausente ou inválido")
    return errs


def atomic_save_backlog(path: Path, data: dict[str, Any], *, backup: bool = True) -> None:
    errs = _validate_backlog(data)
    if errs:
        raise ValueError(f"backlog inválido: {errs}")
    path.parent.mkdir(parents=True, exist_ok=True)
    if backup and path.is_file():
        bak = path.with_suffix(path.suffix + ".bak")
        shutil.copy2(path, bak)
    tmp = path.with_name(f"{path.name}.{uuid.uuid4().hex}.tmp")
    payload = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    tmp.write_text(payload, encoding="utf-8")
    tmp.replace(path)


@contextmanager
def backlog_supervisor_lock(*, expected_host: str | None = None) -> Iterator[dict[str, Any]]:
    _LOCK.parent.mkdir(parents=True, exist_ok=True)
    host = expected_host or _hostname()
    meta: dict[str, Any] = {
        "host": host,
        "pid": os.getpid(),
        "lock_token": uuid.uuid4().hex,
        "started_at": _now_iso(),
    }
    fd: int | None = None
    try:
        fd = os.open(_LOCK, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            fd = None
            handle.write(json.dumps(meta, indent=2))
    except OSError as exc:
        if fd is not None:
            os.close(fd)
        if exc.errno != errno.EEXIST:
            raise
        try:
            existing = json.loads(_LOCK.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            raise RuntimeError("backlog lock corrompido") from exc
        ex_host = str(existing.get("host") or "")
        ex_pid = int(existing.get("pid") or 0)
        if ex_host and ex_host != host:
            raise RuntimeError(f"backlog lock em outro host: {ex_host}") from exc
        if ex_host == host and ex_pid and _pid_alive(ex_pid):
            raise RuntimeError(f"backlog lock ativo: host={ex_host} pid={ex_pid}") from exc
        raise RuntimeError("backlog lock órfão ou concorrente; resolva manualmente") from exc
    try:
        yield meta
    finally:
        if _LOCK.is_file():
            try:
                cur = json.loads(_LOCK.read_text(encoding="utf-8"))
                if cur.get("lock_token") == meta.get("lock_token"):
                    _LOCK.unlink(missing_ok=True)
            except (json.JSONDecodeError, OSError):
                pass


def merge_generate_jobs(
    existing: dict[str, Any],
    new_payload: dict[str, Any],
) -> dict[str, Any]:
    by_id = {str(j["job_id"]): j for j in existing.get("jobs") or []}
    for job in new_payload.get("jobs") or []:
        jid = str(job["job_id"])
        if jid in by_id:
            old = by_id[jid]
            if old.get("execution_state") == "running":
                continue
            if old.get("coverage_state") in {"complete_for_defined_routes"}:
                old["operational_disposition"] = "terminal_for_current_scope"
                continue
            for k in ("priority", "cells_targeted", "cell_states_before", "matrix_hash"):
                if k in job:
                    old[k] = job[k]
        else:
            by_id[jid] = _normalize_job(job)
    merged_jobs = sorted(by_id.values(), key=lambda j: j.get("sort_key", (999, 999, "")))
    return {
        "schema_version": "historical_collection_backlog_v2",
        "updated_at": _now_iso(),
        "matrix_hash": new_payload.get("matrix_hash"),
        "jobs": merged_jobs,
    }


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
        if not clip_window_to_campaign(since, until):
            continue
        stamp = datetime.now(_TZ).strftime("%Y%m%d")
        run_id = f"wave_b_backlog_{src}_{ql.lower().replace('-', '')}_{stamp}"
        pri = priority_quarters.index(ql) if ql in priority_quarters else 100
        src_pri = _SOURCE_PRIORITY.get(src, 80)
        jobs.append(
            {
                "job_id": f"{src}::{ql}",
                "campaign_id": _CAMPAIGN_ID,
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
                "execution_state": "queued",
                "coverage_state": "pending",
                "operational_disposition": "needs_retry",
                "attempts": 0,
                "cells_targeted": len(group),
                "cell_states_before": sorted({c.get("consolidated_state") for c in group}),
                "attempt_history": [],
                "sort_key": (pri, src_pri, src),
            }
        )
    jobs.sort(key=lambda j: j.get("sort_key", (999, 999, "")))
    return {
        "schema_version": "historical_collection_backlog_v2",
        "generated_at": _now_iso(),
        "matrix_hash": matrix.get("matrix_cells_content_sha256"),
        "jobs": jobs,
    }


def _attempt_log_path(run_id: str, attempt: int) -> Path:
    return (
        PROJECT_ROOT
        / f"outputs/campaigns/{_CAMPAIGN_ID}/scrape/backlog_logs/{run_id}_attempt_{attempt:03d}.log"
    )


def run_jobs(
    *,
    backlog_path: Path,
    max_jobs: int,
    dry_run: bool,
    sources: set[str] | None,
) -> int:
    with backlog_supervisor_lock():
        data = _load_backlog(backlog_path)
        jobs: list[dict[str, Any]] = data.get("jobs") or []

        for j in jobs:
            if j.get("execution_state") == "running" and j.get("pid"):
                pid = int(j["pid"])
                j_host = str(j.get("host") or "")
                if j_host and j_host != _hostname():
                    continue
                if not _pid_alive(pid):
                    j["execution_state"] = "interrupted"
                    j["operational_disposition"] = "needs_retry"
                    j["updated_at"] = _now_iso()

        runnable = [
            j
            for j in jobs
            if int(j.get("attempts") or 0) < _MAX_ATTEMPTS_PER_JOB
            and j.get("execution_state") in {"queued", "failed", "interrupted"}
            and j.get("operational_disposition")
            not in {"terminal_for_current_scope", "needs_discovery_diagnosis", "blocked_external"}
            and j.get("coverage_state") not in {"complete_for_defined_routes"}
            and (not sources or str(j.get("source")) in sources)
        ]
        runnable.sort(key=lambda j: j.get("sort_key", (999, 999, "")))

        started = 0
        for job in runnable:
            if started >= max_jobs:
                break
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
            if dry_run:
                print("DRY-RUN", " ".join(cmd))
                continue

            attempt = int(job.get("attempts") or 0) + 1
            job["attempts"] = attempt
            job["execution_state"] = "running"
            attempt_id = f"{job['job_id']}::{attempt}::{uuid.uuid4().hex[:8]}"
            log_path = _attempt_log_path(str(job["run_id"]), attempt)
            log_path.parent.mkdir(parents=True, exist_ok=True)
            job["started_at"] = _now_iso()
            with log_path.open("wb") as logf:
                env = os.environ.copy()
                env["PYTHONPYCACHEPREFIX"] = env.get("PYTHONPYCACHEPREFIX", "/tmp/fsl-pyc")
                proc = subprocess.Popen(
                    cmd,
                    cwd=str(PROJECT_ROOT),
                    stdout=logf,
                    stderr=subprocess.STDOUT,
                    start_new_session=True,
                    env=env,
                )
            job["pid"] = proc.pid
            job["host"] = _hostname()
            job["current_attempt_id"] = attempt_id
            job["log"] = log_path.relative_to(PROJECT_ROOT).as_posix()
            atomic_save_backlog(backlog_path, data)

            proc.wait()
            exit_code = proc.returncode
            job["exit_code"] = exit_code
            job["finished_at"] = _now_iso()
            job["pid"] = None
            job["execution_state"] = "exited" if exit_code == 0 else "failed"
            cov = assess_run_coverage(
                run_id=str(job["run_id"]),
                source=str(job["source"]),
                since=str(job["since"]),
                until=str(job["until"]),
                exit_code=exit_code,
            )
            job.update(cov)
            if exit_code != 0 and attempt < _MAX_ATTEMPTS_PER_JOB:
                job["operational_disposition"] = "needs_retry"
                job["execution_state"] = "queued"
            job["attempt_history"].append(
                {
                    "attempt_id": attempt_id,
                    "run_id": job["run_id"],
                    "started_at": job.get("started_at"),
                    "finished_at": job.get("finished_at"),
                    "exit_code": exit_code,
                    "log": job.get("log"),
                    "coverage_state": job.get("coverage_state"),
                    "operational_disposition": job.get("operational_disposition"),
                }
            )
            job["updated_at"] = _now_iso()
            atomic_save_backlog(backlog_path, data)
            started += 1

        summary = _status_counts(jobs)
        print(json.dumps({"started": started, "states": summary}, indent=2))
    return 0


def _status_counts(jobs: list[dict[str, Any]]) -> dict[str, Any]:
    by_exec: dict[str, int] = {}
    by_cov: dict[str, int] = {}
    for j in jobs:
        e = str(j.get("execution_state") or "unknown")
        c = str(j.get("coverage_state") or "unknown")
        by_exec[e] = by_exec.get(e, 0) + 1
        by_cov[c] = by_cov.get(c, 0) + 1
    return {"execution": by_exec, "coverage": by_cov}


def reconcile_jobs(backlog_path: Path) -> int:
    with backlog_supervisor_lock():
        return _reconcile_jobs_unlocked(backlog_path)


def _reconcile_jobs_unlocked(backlog_path: Path) -> int:
    data = _load_backlog(backlog_path)
    for job in data.get("jobs") or []:
        if not job.get("run_id"):
            continue
        if job.get("execution_state") not in {"exited", "failed", "interrupted"}:
            if job.get("execution_state") in {"queued", "running"}:
                job["coverage_state"] = "pending"
                if job.get("operational_disposition") not in {
                    "terminal_for_current_scope",
                    "needs_discovery_diagnosis",
                    "blocked_external",
                }:
                    job.setdefault("operational_disposition", "needs_retry")
            continue
        cov = assess_run_coverage(
            run_id=str(job["run_id"]),
            source=str(job["source"]),
            since=str(job["since"]),
            until=str(job["until"]),
            exit_code=job.get("exit_code"),
        )
        job.update(cov)
        job["updated_at"] = _now_iso()
    data["reconciled_at"] = _now_iso()
    atomic_save_backlog(backlog_path, data)
    print(json.dumps(_status_counts(data["jobs"]), indent=2))
    return 0


def migrate_from_snapshot(snapshot: Path, operational: Path) -> int:
    if operational.is_file():
        print(json.dumps({"skipped": "operational exists", "path": str(operational)}))
        return 0
    if not snapshot.is_file():
        return 2
    data = _load_backlog(snapshot)
    data["migrated_from"] = snapshot.relative_to(PROJECT_ROOT).as_posix()
    data["schema_version"] = "historical_collection_backlog_v2"
    atomic_save_backlog(operational, data, backup=False)
    reconcile_jobs(operational)
    print(operational)
    return 0


def status_backlog(backlog_path: Path) -> int:
    data = _load_backlog(backlog_path)
    jobs = data.get("jobs") or []
    active = [
        {
            "job_id": j["job_id"],
            "pid": j.get("pid"),
            "log": j.get("log"),
            "run_id": j.get("run_id"),
            "execution_state": j.get("execution_state"),
            "coverage_state": j.get("coverage_state"),
        }
        for j in jobs
        if j.get("execution_state") == "running"
    ]
    print(json.dumps({"states": _status_counts(jobs), "running": active}, indent=2))
    return 0


def main() -> int:
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("generate")
    g.add_argument("--year", type=int, default=2023)
    g.add_argument("--quarters", type=int, nargs="*")
    g.add_argument("--out", type=Path, default=None)
    g.add_argument("--merge", action="store_true", help="Mesclar com backlog operacional sem apagar histórico")
    g.add_argument(
        "--priority",
        default="2023-Q2,2023-Q4,2023-Q1",
    )
    g.add_argument("--sources", type=str, default="", help="Filtrar fontes na geração (vírgula)")
    r = sub.add_parser("run")
    r.add_argument("--backlog", type=Path, default=None)
    r.add_argument("--max-jobs", type=int, default=1)
    r.add_argument("--dry-run", action="store_true")
    r.add_argument("--sources", type=str, default="", help="Filtrar fontes na execução (vírgula)")
    sub.add_parser("status")
    rec = sub.add_parser("reconcile")
    rec.add_argument("--backlog", type=Path, default=None)
    mig = sub.add_parser("migrate")
    mig.add_argument("--from", dest="from_path", type=Path, default=_SNAPSHOT_B6)
    mig.add_argument("--to", dest="to_path", type=Path, default=_OPERATIONAL)
    args = p.parse_args()
    backlog_path = getattr(args, "backlog", None) or _default_backlog_path()

    if args.cmd == "migrate":
        return migrate_from_snapshot(args.from_path, args.to_path)

    if args.cmd == "generate":
        src_set = {s.strip() for s in args.sources.split(",") if s.strip()} or None
        pri = [x.strip() for x in args.priority.split(",") if x.strip()]
        with backlog_supervisor_lock():
            payload = generate_jobs(
                year=args.year,
                quarters=args.quarters,
                sources=src_set,
                priority_quarters=pri,
            )
            out = args.out or backlog_path
            if args.merge or out == _OPERATIONAL:
                existing = _load_backlog(out) if out.is_file() else {"jobs": []}
                payload = merge_generate_jobs(existing, payload)
            atomic_save_backlog(out, payload)
        snap = PROJECT_ROOT / f"docs/research_trail/historical_collection_backlog_snapshot_{datetime.now(_TZ).strftime('%Y%m%d')}.json"
        if out == _OPERATIONAL:
            shutil.copy2(out, snap)
        print(out)
        print(json.dumps({"jobs": len(payload["jobs"])}, indent=2))
        return 0
    if args.cmd == "run":
        src_set = {s.strip() for s in args.sources.split(",") if s.strip()} or None
        return run_jobs(
            backlog_path=backlog_path,
            max_jobs=args.max_jobs,
            dry_run=args.dry_run,
            sources=src_set,
        )
    if args.cmd == "reconcile":
        return reconcile_jobs(backlog_path)
    return status_backlog(backlog_path)


if __name__ == "__main__":
    raise SystemExit(main())