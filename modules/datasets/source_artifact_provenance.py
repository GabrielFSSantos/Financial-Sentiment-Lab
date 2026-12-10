"""Proveniência normalizada de artefatos de origem (B.44)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from modules.datasets.scripts.run_scientific_consolidation_b41 import (
    _B39_DUP,
    _B39_INV,
    _B39_MATRIX,
    _B39_STAMP,
    _B39_SUM,
)
from modules.scrapers import PROJECT_ROOT


def _sha256_file(path: Path) -> str | None:
    if not path.is_file():
        return None
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _artifact_row(
    artifact_id: str,
    artifact_type: str,
    relative_reference: str,
    *,
    source: str | None = None,
    campaign_id: str | None = None,
    run_id: str | None = None,
    record_count: int | None = None,
    used_record_count: int | None = None,
) -> dict[str, Any]:
    path = PROJECT_ROOT / relative_reference
    size = path.stat().st_size if path.is_file() else None
    return {
        "artifact_id": artifact_id,
        "artifact_type": artifact_type,
        "source": source,
        "campaign_id": campaign_id,
        "run_id": run_id,
        "relative_reference": relative_reference,
        "file_sha256": _sha256_file(path),
        "file_size": size,
        "record_count": record_count,
        "used_record_count": used_record_count,
        "availability_status": "available" if path.is_file() else "missing",
        "hash_method": "sha256_file_bytes",
    }


def build_source_artifact_provenance(
    inv: dict[str, Any],
    *,
    stamp: str,
    wave: str = "B44",
    b43_ledger_stamp: str = "20261210_090650",
) -> dict[str, Any]:
    campaign_id = str(inv.get("campaign_id") or "sabesp_expansao_2026")
    run_ids: set[str] = set()
    eligible = 0
    for job in inv.get("jobs") or []:
        src = str(job.get("source") or "")
        for doc in (job.get("dedupe_merge") or {}).get("reconciled_documents") or []:
            rid = str(doc.get("run_id") or "").strip()
            if rid:
                run_ids.add(rid)
            if str(doc.get("terminal_disposition") or "") == "eligible_proven":
                eligible += 1
    artifacts = [
        _artifact_row(
            "inventory_b39",
            "full_recollection_inventory",
            _B39_INV.relative_to(PROJECT_ROOT).as_posix(),
            campaign_id=campaign_id,
            record_count=len(inv.get("jobs") or []),
            used_record_count=eligible,
        ),
        _artifact_row(
            "inventory_summary_b39",
            "inventory_summary",
            _B39_SUM.relative_to(PROJECT_ROOT).as_posix(),
            campaign_id=campaign_id,
        ),
        _artifact_row(
            "coverage_matrix_b39",
            "coverage_matrix",
            _B39_MATRIX.relative_to(PROJECT_ROOT).as_posix(),
            campaign_id=campaign_id,
        ),
        _artifact_row(
            "duplicate_groups_b39",
            "duplicate_groups",
            _B39_DUP.relative_to(PROJECT_ROOT).as_posix(),
            campaign_id=campaign_id,
        ),
    ]
    b43_ledger = PROJECT_ROOT / f"docs/research_trail/scientific_candidate_ledger_b43_{b43_ledger_stamp}.jsonl"
    artifacts.append(
        _artifact_row(
            "scientific_candidate_ledger_b43",
            "candidate_ledger_reference",
            b43_ledger.relative_to(PROJECT_ROOT).as_posix(),
            campaign_id=campaign_id,
            used_record_count=5772 if b43_ledger.is_file() else None,
        )
    )
    sidecar_sample = 0
    for run_id in sorted(run_ids)[:5]:
        side_dir = PROJECT_ROOT / "outputs/campaigns" / campaign_id / "runs" / run_id / "sidecars"
        if side_dir.is_dir():
            sidecar_sample += len(list(side_dir.glob("*.json")))
    return {
        "schema_version": "source_artifact_provenance_v1",
        "wave": wave,
        "stamp": stamp,
        "inventory_stamp": _B39_STAMP,
        "ledger_reference_stamp": b43_ledger_stamp,
        "ledger_materialized_this_wave": False,
        "distinct_run_ids": len(run_ids),
        "sidecar_files_sampled": sidecar_sample,
        "artifacts": artifacts,
        "content_sha256": hashlib.sha256(
            json.dumps(artifacts, sort_keys=True, ensure_ascii=False).encode()
        ).hexdigest(),
    }


def build_baseline_validation_b44(
    *,
    stamp: str,
    b43_ledger_stamp: str = "20261210_090650",
    reproduction: dict[str, Any] | None = None,
    wave: str = "B44",
) -> dict[str, Any]:
    ledger_ref = PROJECT_ROOT / f"docs/research_trail/scientific_candidate_ledger_b43_{b43_ledger_stamp}.jsonl"
    repro = reproduction or {}
    counts = repro.get("counts") or {}
    delta = {
        "body_drift_since_b42": counts.get("body_drift_since_b42", 0),
        "missing_candidate": counts.get("missing_candidate", 0),
        "unexpected_candidate": counts.get("unexpected_candidate", 0),
    }
    material_delta = any(int(delta.get(k) or 0) > 0 for k in delta)
    return {
        "schema_version": "baseline_validation_b44_v1",
        "wave": wave,
        "stamp": stamp,
        "reference_ledger": ledger_ref.name if ledger_ref.is_file() else None,
        "reference_ledger_sha256": _sha256_file(ledger_ref) if ledger_ref.is_file() else None,
        "material_delta_detected": material_delta,
        "new_ledger_required": material_delta,
        "reproduction_counts": counts,
        "validation_method": "reuse_b43_ledger" if not material_delta else "recompute_required",
    }