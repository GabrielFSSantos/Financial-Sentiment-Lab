"""Testes bloqueio reserva temporal."""

from __future__ import annotations

import os

import pytest

from modules.experiment.campaign.temporal_reserve_policy import (
    holdout_panel_evaluation_allowed,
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


def test_holdout_allowed_with_env_override(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FSL_TEMPORAL_EVAL_AUTHORIZED", "1")
    lock = {"execution_mode": "exploratory"}
    assert holdout_panel_evaluation_allowed(lock) is True