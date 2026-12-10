"""Validação estruturada do registro de exposição (B.44)."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from modules.datasets.exposure_policy import ExposurePolicyError, load_registry


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def validate_exposure_registry(
    registry_path: Path,
    *,
    strict: bool = True,
    expected_manifest_path: Path | None = None,
    candidate_ids: frozenset[str] | None = None,
) -> dict[str, Any]:
    """Distingue existência, schema, hash e uso efetivo."""
    resolved = registry_path.expanduser().resolve()
    out: dict[str, Any] = {
        "schema_version": "exposure_registry_validation_v1",
        "registry_path_resolved": str(resolved),
        "registry_file_exists": resolved.is_file(),
        "registry_hash_verified": False,
        "registry_schema_valid": False,
        "registry_content_loaded": False,
        "registry_scope_verified": False,
        "registry_coverage_verified": False,
        "confirmatory_independence_ready": False,
        "fail_closed": True,
        "registry_sha256": None,
        "by_id_count": 0,
        "blocks_evaluation_count": 0,
        "errors": [],
    }
    if not resolved.is_file():
        out["errors"].append("registry_file_missing")
        return out
    out["registry_sha256"] = _sha256_file(resolved)
    try:
        data = load_registry(resolved, required=True, strict=strict)
    except ExposurePolicyError as exc:
        out["errors"].append(str(exc))
        return out
    out["registry_schema_valid"] = True
    out["registry_content_loaded"] = True
    by_id = data.get("by_id") or {}
    out["by_id_count"] = len(by_id)
    blocks = [nid for nid, meta in by_id.items() if meta.get("blocks_evaluation")]
    out["blocks_evaluation_count"] = len(blocks)
    manifest_sha = str(data.get("manifest_sha256") or data.get("content_sha256") or "").strip()
    if expected_manifest_path and expected_manifest_path.is_file():
        digest = _sha256_file(expected_manifest_path)
        out["registry_hash_verified"] = bool(manifest_sha) and digest == manifest_sha.lower()
        if not out["registry_hash_verified"]:
            out["errors"].append("manifest_sha256_mismatch")
    elif manifest_sha:
        out["registry_hash_verified"] = False
        out["errors"].append("manifest_reference_not_provided")
    else:
        out["registry_hash_verified"] = not strict
    out["registry_scope_verified"] = out["by_id_count"] > 0 and all(
        isinstance(meta.get("exposure_class"), str) and meta.get("exposure_class").strip()
        for meta in by_id.values()
    )
    holdout_classes = frozenset({"holdout_temporal", "benchmark_holdout", "exploratory_benchmark"})
    if candidate_ids and blocks:
        exposed_in_candidate = [nid for nid in blocks if nid in candidate_ids]
        external_blocks = [nid for nid in blocks if nid not in candidate_ids]
        out["exposed_ids_in_candidate"] = len(exposed_in_candidate)
        out["external_exposure_ids"] = len(external_blocks)
        external_invalid = [
            nid
            for nid in external_blocks
            if str((by_id.get(nid) or {}).get("exposure_class") or "") not in holdout_classes
        ]
        out["registry_coverage_verified"] = not external_invalid
        if external_invalid:
            out["errors"].append(
                f"exposed_id_outside_candidate_without_holdout_scope:{len(external_invalid)}"
            )
    else:
        out["registry_coverage_verified"] = out["by_id_count"] > 0
    out["confirmatory_independence_ready"] = (
        out["registry_schema_valid"]
        and out["registry_content_loaded"]
        and out["registry_scope_verified"]
        and out["registry_coverage_verified"]
        and out["registry_hash_verified"]
        and not out["errors"]
    )
    out["fail_closed"] = not out["confirmatory_independence_ready"]
    return out


def materialize_exposure_protection_report(
    validation: dict[str, Any],
    *,
    duplicate_map: dict[str, Any] | None = None,
    wave: str = "B44",
) -> dict[str, Any]:
    """Relatório privado — sem publicar IDs sensíveis além de contagens."""
    rel_count = 0
    if duplicate_map:
        rel_count = len(duplicate_map.get("relations") or [])
    return {
        "schema_version": "exposure_protection_from_registry_v2",
        "wave": wave,
        "registry_available": validation.get("registry_file_exists"),
        "registry_validated": validation.get("confirmatory_independence_ready"),
        "fail_closed": validation.get("fail_closed", True),
        "validation_summary": {
            k: validation.get(k)
            for k in (
                "registry_path_resolved",
                "registry_sha256",
                "by_id_count",
                "blocks_evaluation_count",
                "registry_hash_verified",
                "confirmatory_independence_ready",
            )
        },
        "duplicate_relation_edges": rel_count,
        "errors": validation.get("errors") or [],
    }