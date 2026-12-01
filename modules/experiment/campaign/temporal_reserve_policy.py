"""Bloqueios da reserva temporal (contrato research_scope.yaml)."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import yaml

from modules.experiment import PROJECT_ROOT

DEFAULT_SCOPE = PROJECT_ROOT / "configs/campaigns/iti_v2/research_scope.yaml"


class TemporalReserveError(RuntimeError):
    """Avaliação temporal protegida sem autorização."""


def load_research_scope(path: Path | None = None) -> dict[str, Any]:
    scope_path = path or DEFAULT_SCOPE
    if not scope_path.is_file():
        return {}
    return yaml.safe_load(scope_path.read_text(encoding="utf-8")) or {}


def temporal_reserve_locked(scope: dict[str, Any] | None = None) -> bool:
    scope = scope or load_research_scope()
    validation = scope.get("validation") or {}
    return bool(validation.get("temporal_final_locked_until_protocol_freeze"))


def holdout_panel_evaluation_allowed(
    lock: dict[str, Any] | None,
    *,
    scope: dict[str, Any] | None = None,
) -> bool:
    """Permite métricas de painel holdout (reserva candidata) apenas se desbloqueado."""
    scope = scope or load_research_scope()
    if not temporal_reserve_locked(scope):
        return True
    if os.environ.get("FSL_TEMPORAL_EVAL_AUTHORIZED", "").strip().lower() in (
        "1",
        "true",
        "yes",
    ):
        return True
    mode = (lock or {}).get("execution_mode", "exploratory")
    if mode == "confirmatory":
        return _confirmatory_temporal_authorized(scope)
    return False


def _confirmatory_temporal_authorized(scope: dict[str, Any]) -> bool:
    policy = scope.get("execution_policy") or {}
    gate = str(policy.get("confirmatory_after_gate", "G5"))
    if os.environ.get("FSL_TEMPORAL_EVAL_AUTHORIZED", "").strip():
        return True
    auth_file = os.environ.get("FSL_TEMPORAL_AUTH_FILE", "").strip()
    if auth_file and Path(auth_file).is_file():
        try:
            data = json.loads(Path(auth_file).read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return False
        return bool(data.get("authorized")) and str(data.get("gate")) == gate
    return False


def assert_holdout_evaluation_allowed(lock: dict[str, Any] | None) -> None:
    if not holdout_panel_evaluation_allowed(lock):
        raise TemporalReserveError(
            "Avaliação do painel holdout (reserva temporal) bloqueada até autorização "
            "(G5 / FSL_TEMPORAL_EVAL_AUTHORIZED / FSL_TEMPORAL_AUTH_FILE)."
        )