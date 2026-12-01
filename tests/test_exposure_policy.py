"""Testes política de exposição (offline)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from modules.datasets.exposure_policy import ExposurePolicyError, load_blocks_evaluation


def test_load_blocks_evaluation(tmp_path: Path) -> None:
    reg = {
        "by_id": {
            "a": {"blocks_evaluation": True},
            "b": {"blocks_evaluation": False},
            "c": {"blocks_evaluation": True},
        }
    }
    p = tmp_path / "exposure_registry.json"
    p.write_text(json.dumps(reg), encoding="utf-8")
    blocks = load_blocks_evaluation(p)
    assert blocks == frozenset({"a", "c"})


def test_load_blocks_evaluation_missing_optional(tmp_path: Path) -> None:
    missing = tmp_path / "missing.json"
    assert load_blocks_evaluation(missing, required=False) == frozenset()


def test_load_blocks_evaluation_missing_required(tmp_path: Path) -> None:
    missing = tmp_path / "missing.json"
    with pytest.raises(ExposurePolicyError, match="obrigatório"):
        load_blocks_evaluation(missing, required=True)