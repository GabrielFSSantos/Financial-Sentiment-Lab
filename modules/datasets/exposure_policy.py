"""Política de exclusão por exposição metodológica (JSON externo)."""

from __future__ import annotations

import json
from pathlib import Path


class ExposurePolicyError(RuntimeError):
    """Falha ao carregar ou exigir registro de exposição."""


def load_blocks_evaluation(registry_path: Path, *, required: bool = False) -> frozenset[str]:
    """IDs com `blocks_evaluation` no registry.

    Se ``required`` e o arquivo não existir, levanta ``ExposurePolicyError`` (fail-closed).
    """
    if not registry_path.is_file():
        if required:
            raise ExposurePolicyError(
                f"Registro de exposição obrigatório não encontrado: {registry_path}"
            )
        return frozenset()
    data = json.loads(registry_path.read_text(encoding="utf-8"))
    out: set[str] = set()
    for nid, meta in data.get("by_id", {}).items():
        if meta.get("blocks_evaluation"):
            out.add(nid)
    return frozenset(out)


def load_exposure_class(registry_path: Path, class_name: str, *, required: bool = False) -> frozenset[str]:
    if not registry_path.is_file():
        if required:
            raise ExposurePolicyError(
                f"Registro de exposição obrigatório não encontrado: {registry_path}"
            )
        return frozenset()
    data = json.loads(registry_path.read_text(encoding="utf-8"))
    return frozenset(
        nid
        for nid, meta in data.get("by_id", {}).items()
        if meta.get("exposure_class") == class_name
    )