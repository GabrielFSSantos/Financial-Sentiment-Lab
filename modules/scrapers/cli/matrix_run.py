"""Lock e retomada para collect_matrix."""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def acquire_run_lock(run_root: Path, run_id: str) -> Path:
    run_root.mkdir(parents=True, exist_ok=True)
    lock = run_root / ".run.lock"
    if lock.is_file():
        try:
            meta = json.loads(lock.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            meta = {}
        if pid_alive(int(meta.get("pid", 0))):
            raise SystemExit(f"run-id {run_id} em execução (pid {meta.get('pid')})")
    lock.write_text(
        json.dumps(
            {
                "run_id": run_id,
                "pid": os.getpid(),
                "started_at": datetime.now(timezone.utc).isoformat(),
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return lock


def release_run_lock(lock: Path) -> None:
    if lock.is_file():
        lock.unlink(missing_ok=True)


def load_completed_cells(attempts_path: Path) -> set[tuple[str, str, str]]:
    if not attempts_path.is_file():
        return set()
    done: set[tuple[str, str, str]] = set()
    with attempts_path.open(encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                entry: dict[str, Any] = json.loads(line)
            except json.JSONDecodeError:
                continue
            if entry.get("status") == "ok":
                done.add((entry["site"], entry["since"], entry["until"]))
    return done