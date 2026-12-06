"""Gate de integridade da materialização candidata P8 (não aprovação científica)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any


def _sha_file(path: Path) -> str | None:
    if not path.is_file():
        return None
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run_p8_integrity_gate(
    *,
    build_dir: Path,
    manifest: dict[str, Any],
    require_official_v2_comparison: bool = True,
) -> dict[str, Any]:
    errors: list[str] = []
    required_artifacts = [
        "inventory.jsonl",
        "dataset.jsonl",
        "deduplicated_view.jsonl",
        "families.json",
        "inclusion_ledger.jsonl",
        "quarantine.jsonl",
        "input_runs_manifest.json",
        "manifest.json",
        "quality_report.json",
        "comparison_official_v2.json",
    ]
    for name in required_artifacts:
        if not (build_dir / name).is_file():
            errors.append(f"artefato ausente: {name}")

    inv_n = 0
    inv_path = build_dir / "inventory.jsonl"
    if inv_path.is_file():
        inv_n = sum(1 for _ in inv_path.open(encoding="utf-8"))
    declared_phys = int((manifest.get("counts") or {}).get("physical_records", -1))
    if inv_n != declared_phys:
        errors.append(f"inventory.jsonl linhas={inv_n} != manifest physical_records={declared_phys}")

    cmp_state = (manifest.get("comparison_official_v2") or {}).get("state")
    if require_official_v2_comparison and cmp_state == "comparison_not_performed":
        errors.append("comparação v2 não executada mas exigida")
    if cmp_state == "performed" and (manifest.get("comparison_official_v2") or {}).get("skipped_reason"):
        errors.append("comparação v2 marcada performed com skipped_reason")

    if manifest.get("p8_state") == "dataset_materialized" and inv_n == 0:
        errors.append("build vazio declarado materializado")

    stored_hashes = manifest.get("artifact_sha256") or {}
    for rel, expected in stored_hashes.items():
        actual = _sha_file(build_dir / rel)
        if actual != expected:
            errors.append(f"hash divergente: {rel}")

    return {
        "gate": "p8_integrity",
        "ok": not errors,
        "errors": errors,
        "inventory_lines": inv_n,
    }