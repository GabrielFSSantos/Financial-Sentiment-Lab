"""Testes bloqueio reserva temporal."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

from modules.experiment.campaign.temporal_reserve_policy import (
    development_panel_only,
    holdout_panel_evaluation_allowed,
    load_research_scope,
    parse_temporal_auth_env,
    temporal_reserve_locked,
)


@pytest.fixture(autouse=True)
def _clear_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("FSL_TEMPORAL_EVAL_AUTHORIZED", raising=False)
    monkeypatch.delenv("FSL_TEMPORAL_AUTH_FILE", raising=False)


def test_locked_by_default_scope() -> None:
    assert temporal_reserve_locked() is True


def test_holdout_blocked_exploratory_when_locked() -> None:
    lock = {"execution_mode": "exploratory"}
    assert holdout_panel_evaluation_allowed(lock) is False


def test_env_zero_not_authorized(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FSL_TEMPORAL_EVAL_AUTHORIZED", "0")
    assert parse_temporal_auth_env() is False


def test_env_false_not_authorized(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FSL_TEMPORAL_EVAL_AUTHORIZED", "false")
    assert parse_temporal_auth_env() is False


def test_env_one_alone_does_not_unlock_holdout(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FSL_TEMPORAL_EVAL_AUTHORIZED", "1")
    lock = {"execution_mode": "exploratory"}
    assert holdout_panel_evaluation_allowed(lock) is False


def test_empty_scope_is_locked() -> None:
    assert temporal_reserve_locked({}) is True


def test_holdout_allowed_with_auth_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    auth = tmp_path / "auth.json"
    auth.write_text(
        json.dumps(
            {
                "authorized": True,
                "gate": "G5",
                "protocol_lock_sha256": "abc",
                "campaign_id": "iti_v2",
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("FSL_TEMPORAL_AUTH_FILE", str(auth))
    lock = {
        "execution_mode": "confirmatory",
        "hashes": {"protocol_sha256": "abc"},
    }
    scope = load_research_scope()
    assert holdout_panel_evaluation_allowed(lock, scope=scope) is True


def test_development_panel_excludes_reserve(tmp_path: Path) -> None:
    corpus = tmp_path / "corpus"
    corpus.mkdir()
    split = {
        "external_holdout": {
            "status": "selected",
            "cutoff_date_inclusive": "2024-02-06",
            "corpus_date_max": "2024-04-30",
        }
    }
    (corpus / "split_manifest.json").write_text(json.dumps(split), encoding="utf-8")
    panel = pd.DataFrame(
        {
            "period_end": ["2024-01-01", "2024-03-01", "2024-01-15"],
            "x": [1.0, 2.0, 3.0],
        }
    )
    lock = {"execution_mode": "exploratory"}
    dev, meta = development_panel_only(panel, corpus, lock)
    assert meta["excluded_reserve_rows"] == 1
    assert len(dev) == 2
    assert all(pd.Timestamp(d) < pd.Timestamp("2024-02-06") for d in dev["period_end"])