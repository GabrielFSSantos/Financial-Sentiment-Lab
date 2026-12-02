"""Validação de matriz e fechamento da campanha de scraper (sem promoção)."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from modules.datasets.matrix_validation import validate_matrix_run
from modules.scrapers import PROJECT_ROOT
from modules.scrapers.cli.matrix_run import _read_lock_meta, pid_alive


def default_run_root(campaign_id: str, run_id: str) -> Path:
    return PROJECT_ROOT / "data/campaigns" / campaign_id / "scrapers/runs" / run_id




def matrix_is_active(run_root: Path) -> tuple[bool, str]:
    meta = _read_lock_meta(run_root / ".run.lock")
    owner = int(meta.get("pid", 0))
    if owner and pid_alive(owner):
        return True, f"matriz ativa (pid {owner})"
    return False, "livre"


def assert_safe_for_final_build(
    run_root: Path,
    *,
    campaign_id: str = "sabesp_scraper_validation",
    run_id: str = "",
    require_matrix_complete: bool = True,
) -> dict[str, Any]:
    if not run_id:
        run_id = run_root.name
    active, reason = matrix_is_active(run_root)
    if active:
        raise RuntimeError(
            f"build definitivo bloqueado: {reason}. "
            "Use --phase partial ou aguarde o término da coleta."
        )
    validation = validate_matrix_run(campaign_id=campaign_id, run_id=run_id)
    if require_matrix_complete and not validation.get("matrix_complete"):
        raise RuntimeError(
            "matriz inválida para build final: "
            f"{validation.get('cells_ok')}/{validation.get('expected_cells')} células, "
            f"faltando {validation.get('missing_cells_count')}, "
            f"relatórios={validation.get('cells_ok_with_reports')}"
        )
    if not validation.get("matrix_summary_sha256"):
        raise RuntimeError("matrix_summary.json ausente no diretório de relatórios da campanha")
    validation["matrix_active"] = False
    validation["closure_reason"] = reason
    return validation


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