"""Lock e retomada para collect_matrix."""

from __future__ import annotations

import json
import os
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


@dataclass
class RunLockHandle:
    path: Path
    owner_pid: int


def acquire_run_lock(
    run_root: Path,
    run_id: str,
    *,
    campaign_id: str = "",
    config_sha256: str = "",
) -> RunLockHandle:
    """Cria `.run.lock` com O_EXCL; recupera lock abandonado se o pid morreu."""
    run_root.mkdir(parents=True, exist_ok=True)
    lock = run_root / ".run.lock"
    meta = {
        "run_id": run_id,
        "pid": os.getpid(),
        "host": _hostname(),
        "campaign_id": campaign_id,
        "config_sha256": config_sha256,
        "started_at": datetime.now(timezone.utc).isoformat(),
    }
    payload = json.dumps(meta, ensure_ascii=False)
    for attempt in range(3):
        try:
            fd = os.open(str(lock), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(payload)
            return RunLockHandle(path=lock, owner_pid=os.getpid())
        except FileExistsError:
            existing = _read_lock_meta(lock)
            owner = int(existing.get("pid", 0))
            if owner == os.getpid():
                return RunLockHandle(path=lock, owner_pid=os.getpid())
            lock_host = str(existing.get("host", ""))
            if pid_alive(owner):
                if lock_host and lock_host != _hostname():
                    raise SystemExit(
                        f"run-id {run_id} em execução em outro host "
                        f"({lock_host}, pid {owner})"
                    )
                raise SystemExit(
                    f"run-id {run_id} em execução (pid {owner} em {lock_host or '?'})"
                )
            if lock_host and lock_host != _hostname():
                raise SystemExit(
                    f"run-id {run_id}: lock abandonado em {lock_host}; "
                    "liberação manual necessária"
                )
            lock.unlink(missing_ok=True)
            continue
    raise SystemExit(f"não foi possível adquirir lock para run-id {run_id}")


def release_run_lock(handle: RunLockHandle | Path | None) -> None:
    if handle is None:
        return
    lock = handle.path if isinstance(handle, RunLockHandle) else handle
    if not lock.is_file():
        return
    meta = _read_lock_meta(lock)
    owner = int(meta.get("pid", 0))
    if owner not in (0, os.getpid()):
        return
    lock.unlink(missing_ok=True)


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
    return {
        **partial,
        "entries": entries,
        "cells_logged": len(entries),
        "cells_planned": cells_planned,
        "matrix_scope": matrix_scope,
    }