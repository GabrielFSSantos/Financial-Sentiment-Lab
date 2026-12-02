"""Política de exclusão por exposição metodológica (JSON externo)."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any

SUPPORTED_POLICY_VERSIONS = frozenset(
    {"2026-11-28", "2026-12-02", "exposure_registry_1"}
)


class ExposurePolicyError(RuntimeError):
    """Falha ao carregar ou exigir registro de exposição."""


def _registry_version(data: dict[str, Any]) -> str | None:
    raw = data.get("schema_version") or data.get("policy_version")
    if raw is None:
        return None
    return str(raw).strip()


def _validate_by_id(
    by_id: Any, *, required: bool, strict: bool
) -> dict[str, dict[str, Any]]:
    if not isinstance(by_id, dict):
        raise ExposurePolicyError("Campo by_id ausente ou não é objeto")
    if required and not by_id:
        raise ExposurePolicyError("Registro de exposição vazio (by_id sem entradas)")
    valid: dict[str, dict[str, Any]] = {}
    for nid, meta in by_id.items():
        if not isinstance(nid, str) or not nid.strip():
            raise ExposurePolicyError("Chave by_id inválida")
        if not isinstance(meta, dict):
            raise ExposurePolicyError(f"Metadados inválidos para {nid}")
        if strict or required:
            if "blocks_evaluation" not in meta:
                raise ExposurePolicyError(f"blocks_evaluation ausente em {nid}")
            if not isinstance(meta["blocks_evaluation"], bool):
                raise ExposurePolicyError(f"blocks_evaluation deve ser bool em {nid}")
            exposure_class = meta.get("exposure_class")
            if not isinstance(exposure_class, str) or not exposure_class.strip():
                raise ExposurePolicyError(f"exposure_class ausente em {nid}")
        elif "blocks_evaluation" in meta and not isinstance(meta["blocks_evaluation"], bool):
            raise ExposurePolicyError(f"blocks_evaluation deve ser bool em {nid}")
        if "exposure_class" in meta and meta["exposure_class"] is not None:
            if not isinstance(meta["exposure_class"], str):
                raise ExposurePolicyError(f"exposure_class deve ser str em {nid}")
        valid[nid] = meta
    if required and not valid:
        raise ExposurePolicyError("Nenhum ID válido em by_id")
    return valid


def _verify_manifest_hash(
    data: dict[str, Any], registry_path: Path, *, strict: bool
) -> None:
    expected = data.get("manifest_sha256") or data.get("content_sha256")
    manifest_env = os.environ.get("FSL_OFFICIAL_MANIFEST", "").strip()
    if strict:
        if not expected:
            raise ExposurePolicyError(
                "manifest_sha256 obrigatório no registry em modo strict"
            )
        if not manifest_env:
            raise ExposurePolicyError(
                "FSL_OFFICIAL_MANIFEST obrigatório em modo strict"
            )
    if not expected:
        return
    if not manifest_env:
        return
    manifest_path = Path(manifest_env)
    if not manifest_path.is_file():
        raise ExposurePolicyError(
            f"FSL_OFFICIAL_MANIFEST definido mas arquivo ausente: {manifest_path}"
        )
    digest = hashlib.sha256(manifest_path.read_bytes()).hexdigest()
    if digest != str(expected).strip().lower():
        raise ExposurePolicyError(
            "Hash do manifesto oficial diverge do registrado em exposure_registry"
        )


def load_registry(
    registry_path: Path, *, required: bool = False, strict: bool = False
) -> dict[str, Any]:
    """Carrega e valida o JSON de exposição."""
    if strict and not required:
        required = True
    if not registry_path.is_file():
        if required:
            raise ExposurePolicyError(
                f"Registro de exposição obrigatório não encontrado: {registry_path}"
            )
        return {}
    try:
        data = json.loads(registry_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ExposurePolicyError(f"JSON inválido em {registry_path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ExposurePolicyError("Registro de exposição deve ser um objeto JSON")
    if required:
        version = _registry_version(data)
        if not version:
            raise ExposurePolicyError(
                "schema_version ou policy_version obrigatório quando required=True"
            )
        if version not in SUPPORTED_POLICY_VERSIONS:
            raise ExposurePolicyError(f"Versão de política não suportada: {version}")
    by_id = data.get("by_id", {})
    data["by_id"] = _validate_by_id(by_id, required=required, strict=strict)
    if required or strict:
        _verify_manifest_hash(data, registry_path, strict=strict)
    return data


def load_blocks_evaluation(
    registry_path: Path, *, required: bool = False, strict: bool = False
) -> frozenset[str]:
    data = load_registry(registry_path, required=required, strict=strict)
    if not data:
        return frozenset()
    out: set[str] = set()
    for nid, meta in data.get("by_id", {}).items():
        if meta.get("blocks_evaluation"):
            out.add(nid)
    return frozenset(out)


def load_exposure_class(
    registry_path: Path, class_name: str, *, required: bool = False, strict: bool = False
) -> frozenset[str]:
    data = load_registry(registry_path, required=required, strict=strict)
    if not data:
        return frozenset()
    return frozenset(
        nid
        for nid, meta in data.get("by_id", {}).items()
        if meta.get("exposure_class") == class_name
    )