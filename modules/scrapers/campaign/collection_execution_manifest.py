"""Resolução explícita do manifesto de execução da campanha (B.51+)."""

from __future__ import annotations

import json
import os
from datetime import date, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from modules.scrapers import PROJECT_ROOT

_ENV_KEY = "COLLECTION_EXECUTION_MANIFEST"
_DEFAULT_REL = (
    "configs/campaigns/sabesp_expansao_2026/collection_execution_manifest_b50_20261210.json"
)
_CANDIDATE_TEMPORAL_CUT = date(2026, 12, 7)
_TZ = ZoneInfo("America/Sao_Paulo")
_CAMPAIGN_PLANNED_END = date(2026, 12, 31)


def resolve_execution_manifest_path(explicit: str | Path | None = None) -> Path:
    if explicit is not None and str(explicit).strip():
        p = Path(explicit)
        return p if p.is_absolute() else PROJECT_ROOT / p
    env = os.environ.get(_ENV_KEY, "").strip()
    if env:
        p = Path(env)
        return p if p.is_absolute() else PROJECT_ROOT / env
    return PROJECT_ROOT / _DEFAULT_REL


class ExecutionManifestError(RuntimeError):
    """Manifesto de execução ausente, ilegível ou vazio."""


def load_execution_manifest(
    explicit: str | Path | None = None,
    *,
    required: bool = False,
) -> dict[str, Any]:
    path = resolve_execution_manifest_path(explicit)
    if not path.is_file():
        if required:
            raise ExecutionManifestError(f"execution_manifest_missing:{path}")
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        if required:
            raise ExecutionManifestError(f"execution_manifest_invalid_json:{path}") from exc
        return {}
    if not isinstance(data, dict):
        if required:
            raise ExecutionManifestError(f"execution_manifest_not_object:{path}")
        return {}
    if required and not data.get("collection_round"):
        raise ExecutionManifestError(f"execution_manifest_empty_or_incomplete:{path}")
    return data


def manifest_collection_round(manifest: dict[str, Any] | None = None) -> str:
    man = manifest if manifest is not None else load_execution_manifest()
    return str(man.get("collection_round") or "full_recollection_b11")


def _today_sp() -> date:
    return datetime.now(_TZ).date()


def manifest_temporal_summary(manifest: dict[str, Any] | None = None) -> dict[str, str]:
    """Separa planned_end, effective_until, observed_until e corte candidato B.43."""
    man = manifest if manifest is not None else load_execution_manifest()
    temporal = man.get("temporal") or {}
    planned_raw = str(temporal.get("planned_end") or _CAMPAIGN_PLANNED_END.isoformat())[:10]
    effective_raw = str(temporal.get("effective_until") or planned_raw)[:10]
    try:
        planned_end = date.fromisoformat(planned_raw)
    except ValueError:
        planned_end = _CAMPAIGN_PLANNED_END
    try:
        effective_until = date.fromisoformat(effective_raw)
    except ValueError:
        effective_until = planned_end
    today = _today_sp()
    observed_until = min(effective_until, planned_end, today)
    return {
        "planned_end": planned_end.isoformat(),
        "effective_until": effective_until.isoformat(),
        "observed_until": observed_until.isoformat(),
        "candidate_temporal_cut": _CANDIDATE_TEMPORAL_CUT.isoformat(),
        "manifest_path": resolve_execution_manifest_path().relative_to(PROJECT_ROOT).as_posix(),
    }


def campaign_effective_until(
    *,
    manifest: dict[str, Any] | None = None,
    today: date | None = None,
) -> date:
    """Limite civil operacional: não aceita datas futuras além de hoje."""
    summary = manifest_temporal_summary(manifest)
    try:
        effective = date.fromisoformat(summary["effective_until"])
        planned = date.fromisoformat(summary["planned_end"])
    except ValueError:
        effective, planned = _CAMPAIGN_PLANNED_END, _CAMPAIGN_PLANNED_END
    ref = today or _today_sp()
    return min(effective, planned, ref)