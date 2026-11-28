"""Política de exclusão por exposição metodológica (JSON externo)."""

from __future__ import annotations

import json
from pathlib import Path


def load_blocks_evaluation(registry_path: Path) -> frozenset[str]:
    if not registry_path.is_file():
        return frozenset()
    data = json.loads(registry_path.read_text(encoding="utf-8"))
    out: set[str] = set()
    for nid, meta in data.get("by_id", {}).items():
        if meta.get("blocks_evaluation"):
            out.add(nid)
    return frozenset(out)


def load_exposure_class(registry_path: Path, class_name: str) -> frozenset[str]:
    if not registry_path.is_file():
        return frozenset()
    data = json.loads(registry_path.read_text(encoding="utf-8"))
    return frozenset(
        nid
        for nid, meta in data.get("by_id", {}).items()
        if meta.get("exposure_class") == class_name
    )