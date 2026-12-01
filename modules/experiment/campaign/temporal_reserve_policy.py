"""Bloqueios da reserva temporal (contrato research_scope.yaml)."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pandas as pd
import yaml

from modules.experiment import PROJECT_ROOT
from modules.experiment.campaign.protocol_lock import verify_protocol_lock_integrity

DEFAULT_SCOPE = PROJECT_ROOT / "configs/campaigns/iti_v2/research_scope.yaml"

_AUTH_ALLOW = frozenset({"1", "true", "yes"})
_AUTH_DENY = frozenset({"0", "false", "no", ""})


class TemporalReserveError(RuntimeError):
    """Avaliação temporal protegida sem autorização."""


def parse_temporal_auth_env() -> bool:
    raw = os.environ.get("FSL_TEMPORAL_EVAL_AUTHORIZED", "").strip().lower()
    if not raw:
        return False
    if raw in _AUTH_DENY:
        return False
    if raw in _AUTH_ALLOW:
        return True
    return False


def load_research_scope(path: Path | None = None) -> dict[str, Any]:
    scope_path = path or DEFAULT_SCOPE
    if not scope_path.is_file():
        return {}
    loaded = yaml.safe_load(scope_path.read_text(encoding="utf-8"))
    return loaded if isinstance(loaded, dict) else {}


def temporal_reserve_locked(scope: dict[str, Any] | None = None) -> bool:
    """Fail-closed: sem contrato válido, assume reserva bloqueada."""
    scope = scope or load_research_scope()
    if not scope:
        return True
    validation = scope.get("validation")
    if not isinstance(validation, dict):
        return True
    if "temporal_final_locked_until_protocol_freeze" not in validation:
        return True
    return bool(validation.get("temporal_final_locked_until_protocol_freeze"))


def _confirmatory_temporal_authorized(scope: dict[str, Any], lock: dict[str, Any] | None) -> bool:
    if parse_temporal_auth_env():
        auth_file = os.environ.get("FSL_TEMPORAL_AUTH_FILE", "").strip()
        if auth_file:
            return _auth_file_valid(auth_file, scope, lock)
        return False
    auth_file = os.environ.get("FSL_TEMPORAL_AUTH_FILE", "").strip()
    if auth_file and Path(auth_file).is_file():
        return _auth_file_valid(auth_file, scope, lock)
    return False


def _auth_file_valid(auth_file: str, scope: dict[str, Any], lock: dict[str, Any] | None) -> bool:
    path = Path(auth_file)
    if not path.is_file():
        return False
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return False
    if not isinstance(data, dict) or not data.get("authorized"):
        return False
    policy = scope.get("execution_policy") or {}
    gate = str(policy.get("confirmatory_after_gate", "G5"))
    if str(data.get("gate")) != gate:
        return False
    lock_hashes = (lock or {}).get("hashes") or {}
    proto = data.get("protocol_lock_sha256")
    if proto and lock_hashes.get("protocol_sha256") and proto != lock_hashes.get("protocol_sha256"):
        return False
    return True


def holdout_panel_evaluation_allowed(
    lock: dict[str, Any] | None,
    *,
    scope: dict[str, Any] | None = None,
) -> bool:
    scope = scope or load_research_scope()
    if not temporal_reserve_locked(scope):
        return True
    mode = (lock or {}).get("execution_mode", "exploratory")
    if mode == "confirmatory":
        return _confirmatory_temporal_authorized(scope, lock)
    if parse_temporal_auth_env():
        return _confirmatory_temporal_authorized(scope, lock)
    return False


def assert_protocol_lock_for_protected_eval(
    corpus_dir: Path,
    lock: dict[str, Any] | None,
    *,
    project_root: Path = PROJECT_ROOT,
) -> None:
    if lock is None:
        raise TemporalReserveError("protocol_lock ausente para avaliação protegida")
    ok, errors = verify_protocol_lock_integrity(corpus_dir, project_root=project_root)
    if not ok:
        raise TemporalReserveError(
            f"Integridade do protocol_lock falhou: {'; '.join(errors[:5])}"
        )


def holdout_window_from_corpus(corpus_dir: Path) -> tuple[pd.Timestamp | None, pd.Timestamp | None]:
    split_path = corpus_dir / "split_manifest.json"
    if not split_path.is_file():
        return None, None
    split = json.loads(split_path.read_text(encoding="utf-8"))
    holdout = split.get("external_holdout", {})
    if holdout.get("status") != "selected" or not holdout.get("cutoff_date_inclusive"):
        return None, None
    cutoff = pd.Timestamp(holdout["cutoff_date_inclusive"])
    holdout_end_raw = holdout.get("corpus_date_max")
    holdout_end = (
        pd.Timestamp(holdout_end_raw).normalize() if holdout_end_raw else None
    )
    return cutoff, holdout_end


def _panel_date_series(panel: pd.DataFrame) -> pd.Series:
    col = "period_end" if "period_end" in panel.columns else "date"
    return pd.to_datetime(panel.get(col), errors="coerce").dt.normalize()


def development_panel_only(
    panel: pd.DataFrame,
    corpus_dir: Path,
    lock: dict[str, Any] | None,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Remove observações da reserva temporal quando a avaliação holdout não está autorizada."""
    meta: dict[str, Any] = {
        "holdout_evaluation_allowed": holdout_panel_evaluation_allowed(lock),
    }
    if holdout_panel_evaluation_allowed(lock):
        meta["rows_in"] = len(panel)
        meta["rows_out"] = len(panel)
        meta["excluded_reserve_rows"] = 0
        return panel, meta

    cutoff, holdout_end = holdout_window_from_corpus(corpus_dir)
    if cutoff is None:
        meta["rows_in"] = len(panel)
        meta["rows_out"] = len(panel)
        meta["excluded_reserve_rows"] = 0
        meta["note"] = "sem janela holdout no split_manifest"
        return panel, meta

    date_series = _panel_date_series(panel)
    dev_mask = date_series < cutoff
    if holdout_end is not None:
        reserve_mask = (date_series >= cutoff) & (date_series <= holdout_end)
    else:
        reserve_mask = date_series >= cutoff
    excluded = int(reserve_mask.sum())
    dev_panel = panel.loc[dev_mask].copy()
    if "split_tag" not in dev_panel.columns:
        dev_panel = dev_panel.assign(split_tag="development")
    meta.update(
        {
            "rows_in": len(panel),
            "rows_out": len(dev_panel),
            "excluded_reserve_rows": excluded,
            "cutoff_date_inclusive": str(cutoff.date()),
            "holdout_end": str(holdout_end.date()) if holdout_end is not None else None,
        }
    )
    return dev_panel, meta


def assert_holdout_evaluation_allowed(lock: dict[str, Any] | None, corpus_dir: Path) -> None:
    if not holdout_panel_evaluation_allowed(lock):
        raise TemporalReserveError(
            "Avaliação do painel holdout bloqueada até autorização (G5 / FSL_TEMPORAL_AUTH_FILE)."
        )
    assert_protocol_lock_for_protected_eval(corpus_dir, lock)