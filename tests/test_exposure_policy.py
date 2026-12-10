"""Testes política de exposição (offline)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from modules.datasets.exposure_policy import ExposurePolicyError, load_blocks_evaluation, load_registry


def _valid_registry() -> dict:
    return {
        "policy_version": "2026-11-28",
        "by_id": {
            "a": {"blocks_evaluation": True, "exposure_class": "none"},
            "b": {"blocks_evaluation": False, "exposure_class": "none"},
            "c": {"blocks_evaluation": True, "exposure_class": "holdout_temporal"},
        },
    }


def test_load_blocks_evaluation(tmp_path: Path) -> None:
    p = tmp_path / "exposure_registry.json"
    p.write_text(json.dumps(_valid_registry()), encoding="utf-8")
    blocks = load_blocks_evaluation(p, required=True)
    assert blocks == frozenset({"a", "c"})


def test_load_blocks_evaluation_missing_optional(tmp_path: Path) -> None:
    missing = tmp_path / "missing.json"
    assert load_blocks_evaluation(missing, required=False) == frozenset()


def test_load_blocks_evaluation_missing_required(tmp_path: Path) -> None:
    missing = tmp_path / "missing.json"
    with pytest.raises(ExposurePolicyError, match="obrigatório"):
        load_blocks_evaluation(missing, required=True)


def test_required_rejects_empty_object(tmp_path: Path) -> None:
    p = tmp_path / "empty.json"
    p.write_text(json.dumps({"policy_version": "2026-11-28", "by_id": {}}), encoding="utf-8")
    with pytest.raises(ExposurePolicyError, match="by_id"):
        load_registry(p, required=True)


def test_required_rejects_invalid_json(tmp_path: Path) -> None:
    p = tmp_path / "bad.json"
    p.write_text("{", encoding="utf-8")
    with pytest.raises(ExposurePolicyError, match="JSON inválido"):
        load_registry(p, required=True)


def test_required_rejects_unsupported_version(tmp_path: Path) -> None:
    data = _valid_registry()
    data["policy_version"] = "2099-01-01"
    p = tmp_path / "v.json"
    p.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ExposurePolicyError, match="não suportada"):
        load_registry(p, required=True)


def test_strict_rejects_incomplete_meta(tmp_path: Path) -> None:
    data = {"policy_version": "2026-11-28", "by_id": {"x": {}}}
    p = tmp_path / "v.json"
    p.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ExposurePolicyError, match="blocks_evaluation"):
        load_registry(p, required=True, strict=True)


def test_external_holdout_allowed_outside_candidate(tmp_path: Path) -> None:
    from modules.datasets.exposure_registry_validation import validate_exposure_registry

    reg = {
        "policy_version": "2026-11-28",
        "manifest_sha256": "a" * 64,
        "by_id": {
            "in_corpus": {"blocks_evaluation": True, "exposure_class": "none"},
            "holdout_only": {
                "blocks_evaluation": True,
                "exposure_class": "holdout_temporal",
            },
        },
    }
    p = tmp_path / "reg.json"
    p.write_text(json.dumps(reg), encoding="utf-8")
    manifest = tmp_path / "manifest.json"
    manifest.write_text("{}", encoding="utf-8")
    out = validate_exposure_registry(
        p,
        strict=False,
        expected_manifest_path=manifest,
        candidate_ids=frozenset({"in_corpus"}),
    )
    assert out["registry_coverage_verified"] is True
    assert out["external_exposure_ids"] == 1


def test_blocks_evaluation_invalid_type(tmp_path: Path) -> None:
    data = _valid_registry()
    data["by_id"]["a"]["blocks_evaluation"] = "yes"
    p = tmp_path / "v.json"
    p.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ExposurePolicyError, match="blocks_evaluation"):
        load_registry(p, required=True)