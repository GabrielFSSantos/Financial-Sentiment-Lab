"""Lock e retomada para collect_matrix."""

from __future__ import annotations

import json
import os
import secrets
import socket
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from modules.scrapers.campaign.coverage_status import is_cell_resume_terminal


def pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def _hostname() -> str:
    return socket.gethostname()


def _read_lock_meta(lock: Path) -> dict[str, Any]:
    if not lock.is_file():
        return {}
    try:
        data = json.loads(lock.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


@dataclass(frozen=True)
class RunLockHandle:
    path: Path
    owner_pid: int
    owner_host: str
    lock_token: str


def acquire_run_lock(
    run_root: Path,
    run_id: str,
    *,
    campaign_id: str = "",
    config_sha256: str = "",
) -> RunLockHandle:
    """Cria `.run.lock` com O_EXCL; recupera lock abandonado somente no mesmo host."""
    run_root.mkdir(parents=True, exist_ok=True)
    lock = run_root / ".run.lock"
    local_host = _hostname()
    token = secrets.token_hex(16)
    meta = {
        "run_id": run_id,
        "pid": os.getpid(),
        "host": local_host,
        "lock_token": token,
        "campaign_id": campaign_id,
        "config_sha256": config_sha256,
        "started_at": datetime.now(timezone.utc).isoformat(),
    }
    payload = json.dumps(meta, ensure_ascii=False)
    for _attempt in range(3):
        try:
            fd = os.open(str(lock), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(payload)
            return RunLockHandle(
                path=lock,
                owner_pid=os.getpid(),
                owner_host=local_host,
                lock_token=token,
            )
        except FileExistsError:
            existing = _read_lock_meta(lock)
            owner = int(existing.get("pid", 0))
            lock_host = str(existing.get("host", "")).strip()
            if lock_host and lock_host != local_host:
                raise SystemExit(
                    f"run-id {run_id} em execução em outro host "
                    f"({lock_host}, pid {owner})"
                )
            if lock_host == local_host and pid_alive(owner):
                raise SystemExit(
                    f"run-id {run_id} em execução (pid {owner} em {local_host})"
                )
            if not lock_host:
                raise SystemExit(
                    f"run-id {run_id}: lock sem host identificado; "
                    "liberação manual necessária"
                )
            lock.unlink(missing_ok=True)
            continue
    raise SystemExit(f"não foi possível adquirir lock para run-id {run_id}")


def release_run_lock(handle: RunLockHandle | Path | None) -> None:
    if handle is None:
        return
    if isinstance(handle, RunLockHandle):
        lock = handle.path
        expected_pid = handle.owner_pid
        expected_host = handle.owner_host
        expected_token = handle.lock_token
    else:
        lock = handle
        expected_pid = os.getpid()
        expected_host = _hostname()
        expected_token = ""
    if not lock.is_file():
        return
    meta = _read_lock_meta(lock)
    owner = int(meta.get("pid", 0))
    lock_host = str(meta.get("host", "")).strip()
    lock_token = str(meta.get("lock_token", ""))
    if lock_host and lock_host != expected_host:
        return
    if owner != expected_pid:
        return
    if expected_token and lock_token and lock_token != expected_token:
        return
    lock.unlink(missing_ok=True)


def atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def record_lock_blocked_attempt(
    run_root: Path,
    *,
    run_id: str,
    detail: str,
) -> None:
    run_root.mkdir(parents=True, exist_ok=True)
    path = run_root / "lock_blocked.jsonl"
    row = {
        "at": datetime.now(timezone.utc).isoformat(),
        "run_id": run_id,
        "host": _hostname(),
        "pid": os.getpid(),
        "detail": detail[:500],
    }
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def _cell_report_ok(
    reports_dir: Path,
    site: str,
    since: str,
    until: str,
    *,
    expansion_mode: bool = False,
) -> bool:
    report = reports_dir / f"{site}_{since}_{until}.json"
    if not report.is_file():
        return False
    try:
        data = json.loads(report.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return False
    if data.get("status") != "ok":
        return False
    if "added_rows" not in data:
        return False
    cov = data.get("coverage_status")
    discovery = data.get("discovery") if isinstance(data.get("discovery"), dict) else None
    if cov is None or cov == "":
        return not expansion_mode
    return is_cell_resume_terminal(
        coverage_status=str(cov),
        discovery=discovery,
        expansion_mode=expansion_mode,
    )


def load_completed_cells(
    attempts_path: Path,
    *,
    reports_dir: Path | None = None,
    require_cell_reports: bool = True,
    expansion_mode: bool = False,
) -> set[tuple[str, str, str]]:
    """Células concluídas: último status `ok` no log e relatório de célula consistente."""
    if not attempts_path.is_file():
        return set()
    last_status: dict[tuple[str, str, str], str] = {}
    with attempts_path.open(encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                entry: dict[str, Any] = json.loads(line)
            except json.JSONDecodeError:
                continue
            key = (entry.get("site"), entry.get("since"), entry.get("until"))
            if not all(key):
                continue
            last_status[(str(key[0]), str(key[1]), str(key[2]))] = str(
                entry.get("status", "")
            )
    done: set[tuple[str, str, str]] = set()
    for cell, status in last_status.items():
        if status != "ok":
            continue
        if require_cell_reports and reports_dir is not None:
            if not _cell_report_ok(reports_dir, *cell, expansion_mode=expansion_mode):
                continue
        done.add(cell)
    return done


def merge_matrix_summaries(
    existing: dict[str, Any] | None,
    partial: dict[str, Any],
) -> dict[str, Any]:
    """Mescla entradas por (site, since, until) sem descartar células de outras execuções."""
    merged: dict[tuple[str, str, str], dict[str, Any]] = {}
    if existing:
        for entry in existing.get("entries") or []:
            if not isinstance(entry, dict):
                continue
            key = (entry.get("site"), entry.get("since"), entry.get("until"))
            if all(key):
                merged[(str(key[0]), str(key[1]), str(key[2]))] = dict(entry)
    for entry in partial.get("entries") or []:
        if not isinstance(entry, dict):
            continue
        key = (entry.get("site"), entry.get("since"), entry.get("until"))
        if not all(key):
            continue
        cell = (str(key[0]), str(key[1]), str(key[2]))
        incoming = dict(entry)
        if incoming.get("status") == "skipped_resume" and cell in merged:
            prev = merged[cell]
            if prev.get("status") != "skipped_resume":
                continue
        merged[cell] = incoming
    entries = [merged[k] for k in sorted(merged)]
    cells_planned = partial.get("cells_planned")
    if existing and existing.get("cells_planned"):
        cells_planned = max(int(existing.get("cells_planned") or 0), int(cells_planned or 0))
    matrix_scope = partial.get("matrix_scope") or (existing or {}).get("matrix_scope")
    operational = partial.get("operational") or (existing or {}).get("operational")
    return {
        **partial,
        "entries": entries,
        "cells_logged": len(entries),
        "cells_planned": cells_planned,
        "matrix_scope": matrix_scope,
        "operational": operational,
    }


def summarize_operational(entries: list[dict[str, Any]], *, cells_planned: int) -> dict[str, int]:
    counts = {
        "cells_planned_scope": cells_planned,
        "cells_logged": len(entries),
        "cells_ok": 0,
        "cells_error": 0,
        "cells_skipped": 0,
        "cells_discovery_incomplete": 0,
        "cells_no_candidates": 0,
        "cells_complete_routes": 0,
        "cells_recovery_incomplete": 0,
    }
    for entry in entries:
        status = str(entry.get("status", ""))
        if status == "ok":
            counts["cells_ok"] += 1
        elif status == "error":
            counts["cells_error"] += 1
        else:
            counts["cells_skipped"] += 1
        cov = str(entry.get("coverage_status", ""))
        if cov == "discovery_incomplete":
            counts["cells_discovery_incomplete"] += 1
        elif cov == "no_candidates_found":
            counts["cells_no_candidates"] += 1
        elif cov == "complete_for_defined_routes":
            counts["cells_complete_routes"] += 1
        elif cov == "recovery_incomplete":
            counts["cells_recovery_incomplete"] += 1
    return counts