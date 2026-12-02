"""Validação de matriz e fechamento da campanha de scraper (sem promoção)."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from modules.scrapers import PROJECT_ROOT
from modules.scrapers.cli.matrix_run import load_completed_cells, pid_alive


def default_run_root(campaign_id: str, run_id: str) -> Path:
    return PROJECT_ROOT / "data/campaigns" / campaign_id / "scrapers/runs" / run_id


def read_run_lock_meta(run_root: Path) -> dict[str, Any]:
    lock = run_root / ".run.lock"
    if not lock.is_file():
        return {}
    try:
        data = json.loads(lock.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


def matrix_is_active(run_root: Path) -> tuple[bool, str]:
    meta = read_run_lock_meta(run_root)
    owner = int(meta.get("pid", 0))
    if owner and pid_alive(owner):
        return True, f"matriz ativa (pid {owner})"
    return False, "livre"


def assert_safe_for_final_build(
    run_root: Path,
    *,
    expected_cells: int = 120,
    require_matrix_complete: bool = True,
) -> dict[str, Any]:
    active, reason = matrix_is_active(run_root)
    if active:
        raise RuntimeError(
            f"build definitivo bloqueado: {reason}. "
            "Use --phase partial ou aguarde o término da coleta."
        )
    attempts = run_root / "attempts.jsonl"
    reports = run_root / "reports"
    completed = load_completed_cells(
        attempts,
        reports_dir=reports if reports.is_dir() else None,
        require_cell_reports=reports.is_dir(),
    )
    report: dict[str, Any] = {
        "run_root": str(run_root),
        "matrix_active": False,
        "cells_completed": len(completed),
        "expected_cells": expected_cells,
        "matrix_complete": len(completed) >= expected_cells,
    }
    if require_matrix_complete and len(completed) < expected_cells:
        raise RuntimeError(
            f"matriz incompleta: {len(completed)}/{expected_cells} células ok — "
            "build definitivo não autorizado"
        )
    return report


def new_build_id(*, phase: str) -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"{stamp}_{phase}"


def resolve_output_dir(candidates_root: Path, build_id: str, *, allow_overwrite: bool) -> Path:
    target = candidates_root / build_id
    if target.exists() and any(target.iterdir()) and not allow_overwrite:
        raise FileExistsError(
            f"saída {target} já existe — defina --build-id ou --allow-overwrite"
        )
    return target