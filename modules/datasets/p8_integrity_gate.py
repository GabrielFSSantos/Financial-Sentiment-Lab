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


def _manifest_int(counts: dict[str, Any], key: str) -> int:
    if key not in counts:
        return -1
    raw = counts.get(key)
    if raw is None:
        return -1
    return int(raw)


def _load_jsonl_ids(path: Path) -> set[str]:
    ids: set[str] = set()
    if not path.is_file():
        return ids
    for line in path.open(encoding="utf-8"):
        line = line.strip()
        if not line:
            continue
        row = json.loads(line)
        rid = str(row.get("id") or "")
        if rid:
            ids.add(rid)
    return ids


def run_p8_integrity_gate(
    *,
    build_dir: Path,
    manifest: dict[str, Any],
) -> dict[str, Any]:
    errors: list[str] = []
    required_artifacts = [
        "inventory.jsonl",
        "dataset.jsonl",
        "eligible_dataset.jsonl",
        "deduplicated_view.jsonl",
        "families.json",
        "inclusion_ledger.jsonl",
        "quarantine.jsonl",
        "structural_review.jsonl",
        "pertinence_review.jsonl",
        "input_runs_manifest.json",
        "manifest.json",
        "quality_report.json",
        "comparison_official_v2.json",
    ]
    for name in required_artifacts:
        if not (build_dir / name).is_file():
            errors.append(f"artefato ausente: {name}")

    if manifest.get("promote_automatically") is not False:
        errors.append("promote_automatically deve ser explicitamente false")

    inv_n = 0
    inv_path = build_dir / "inventory.jsonl"
    if inv_path.is_file():
        inv_n = sum(1 for _ in inv_path.open(encoding="utf-8"))

    ds_n = 0
    ds_path = build_dir / "dataset.jsonl"
    if ds_path.is_file():
        ds_n = sum(1 for _ in ds_path.open(encoding="utf-8"))

    counts = manifest.get("counts") or {}
    declared_eligible = _manifest_int(counts, "eligible_physical_records")
    if declared_eligible < 0:
        declared_eligible = _manifest_int(counts, "physical_records")
    declared_inv = _manifest_int(counts, "inventory_physical_records")

    if declared_inv >= 0 and inv_n != declared_inv:
        errors.append(f"inventory.jsonl linhas={inv_n} != manifest inventory_physical_records={declared_inv}")
    if declared_eligible >= 0 and ds_n != declared_eligible:
        errors.append(f"dataset.jsonl linhas={ds_n} != manifest eligible_physical_records={declared_eligible}")

    quarantine_ids = _load_jsonl_ids(build_dir / "quarantine.jsonl")
    dataset_ids = _load_jsonl_ids(ds_path)
    overlap_q = quarantine_ids & dataset_ids
    if overlap_q:
        errors.append(f"dataset contém {len(overlap_q)} IDs em quarentena")
    review_ids = _load_jsonl_ids(build_dir / "structural_review.jsonl")
    overlap_r = review_ids & dataset_ids
    if overlap_r:
        errors.append(f"dataset contém {len(overlap_r)} IDs em revisão estrutural")
    pert_ids = _load_jsonl_ids(build_dir / "pertinence_review.jsonl")
    overlap_p = pert_ids & dataset_ids
    if overlap_p:
        errors.append(f"dataset contém {len(overlap_p)} IDs em revisão de pertinência")

    contract = manifest.get("build_contract") or {}
    require_cmp = bool(contract.get("require_official_v2_comparison", False))
    cmp_state = (manifest.get("comparison_official_v2") or {}).get("state")
    if require_cmp and cmp_state != "performed":
        errors.append("comparação v2 exigida pelo contrato mas não executada")
    if cmp_state == "performed" and (manifest.get("comparison_official_v2") or {}).get("skipped_reason"):
        errors.append("comparação v2 marcada performed com skipped_reason")

    if manifest.get("p8_state") == "dataset_materialized" and ds_n == 0:
        errors.append("build elegível vazio declarado materializado")

    stored_hashes = manifest.get("artifact_sha256") or {}
    for rel, expected in stored_hashes.items():
        if rel == "manifest.json":
            continue
        if not expected:
            errors.append(f"hash ausente no manifesto: {rel}")
            continue
        actual = _sha_file(build_dir / rel)
        if actual != expected:
            errors.append(f"hash divergente: {rel}")

    for name in required_artifacts:
        if name == "manifest.json":
            continue
        if name not in stored_hashes:
            errors.append(f"hash não registrado para artefato obrigatório: {name}")

    eligible_path = build_dir / "eligible_dataset.jsonl"
    if eligible_path.is_file():
        eligible_ids = _load_jsonl_ids(eligible_path)
        overlap_e = eligible_ids & quarantine_ids
        if overlap_e:
            errors.append(f"eligible_dataset contém {len(overlap_e)} IDs em quarentena")
        overlap_er = eligible_ids & review_ids
        if overlap_er:
            errors.append(f"eligible_dataset contém {len(overlap_er)} IDs em revisão estrutural")
        overlap_ep = eligible_ids & pert_ids
        if overlap_ep:
            errors.append(f"eligible_dataset contém {len(overlap_ep)} IDs em revisão de pertinência")

    return {
        "gate": "p8_integrity",
        "ok": not errors,
        "errors": errors,
        "inventory_lines": inv_n,
        "eligible_lines": ds_n,
    }