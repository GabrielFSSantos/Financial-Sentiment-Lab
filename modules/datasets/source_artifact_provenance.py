"""Proveniência normalizada de artefatos de origem (B.44+)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from modules.datasets.annotation_eligibility import frozen_text_sha256
from modules.datasets.scientific_corpus_views import (
    load_candidate_documents_from_inventory,
    load_sidecar_indices_for_inventory,
)
from modules.datasets.scripts.run_scientific_consolidation_b41 import (
    _B39_DUP,
    _B39_INV,
    _B39_MATRIX,
    _B39_STAMP,
    _B39_SUM,
)
from modules.scrapers import PROJECT_ROOT
from modules.scrapers.schema.document_meta import default_sidecar_path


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
    run_rows = build_campaign_run_provenance_rows(inv)
    sidecar_files = sum(int(r.get("sidecar_line_count") or 0) for r in run_rows)
    payload: dict[str, Any] = {
        "schema_version": "source_artifact_provenance_v2"
        if str(wave).startswith("B45")
        else "source_artifact_provenance_v1",
        "wave": wave,
        "stamp": stamp,
        "inventory_stamp": _B39_STAMP,
        "ledger_reference_stamp": b43_ledger_stamp,
        "ledger_materialized_this_wave": False,
        "distinct_run_ids": len(run_ids),
        "campaign_runs_used": run_rows,
        "sidecar_lines_enumerated": sidecar_files,
        "artifacts": artifacts,
        "content_sha256": hashlib.sha256(
            json.dumps(artifacts, sort_keys=True, ensure_ascii=False).encode()
        ).hexdigest(),
    }
    if str(wave).startswith("B45"):
        payload["provenance_validation"] = build_provenance_validation_artifact(inv)
    return payload


def _count_jsonl_lines(path: Path) -> int:
    if not path.is_file():
        return 0
    return sum(1 for line in path.read_text(encoding="utf-8").splitlines() if line.strip())


def build_campaign_run_provenance_rows(inv: dict[str, Any]) -> list[dict[str, Any]]:
    """Runs efetivamente referenciados no inventário B.39 (sem amostra de 5)."""
    campaign_id = str(inv.get("campaign_id") or "sabesp_expansao_2026")
    by_run: dict[str, dict[str, Any]] = {}
    for job in inv.get("jobs") or []:
        src = str(job.get("source") or "")
        site_key = "cvm_ipe" if src == "cvm_ipe" else ("sabesp_ri" if src == "sabesp_ri" else src)
        for doc in (job.get("dedupe_merge") or {}).get("reconciled_documents") or []:
            run_id = str(doc.get("run_id") or "").strip()
            if not run_id:
                continue
            row = by_run.setdefault(
                run_id,
                {
                    "run_id": run_id,
                    "sources": set(),
                    "eligible_proven_count": 0,
                    "pertinence_review_count": 0,
                },
            )
            row["sources"].add(src)
            disp = str(doc.get("terminal_disposition") or "")
            if disp == "eligible_proven":
                row["eligible_proven_count"] += 1
            elif disp == "pertinence_review":
                row["pertinence_review_count"] += 1
    rows: list[dict[str, Any]] = []
    for run_id in sorted(by_run):
        meta = by_run[run_id]
        sources = sorted(meta["sources"])
        sidecars: list[dict[str, Any]] = []
        for src in sources:
            site_key = "cvm_ipe" if src == "cvm_ipe" else ("sabesp_ri" if src == "sabesp_ri" else src)
            path = default_sidecar_path(campaign=campaign_id, site_key=site_key, run_id=run_id)
            sidecars.append(
                {
                    "source": src,
                    "relative_path": path.relative_to(PROJECT_ROOT).as_posix(),
                    "file_sha256": _sha256_file(path),
                    "sidecar_line_count": _count_jsonl_lines(path),
                    "availability_status": "available" if path.is_file() else "missing",
                }
            )
        rows.append(
            {
                "run_id": run_id,
                "sources": sources,
                "eligible_proven_count": meta["eligible_proven_count"],
                "pertinence_review_count": meta["pertinence_review_count"],
                "sidecars": sidecars,
            }
        )
    return rows


def build_provenance_drift_report(
    inv: dict[str, Any],
    *,
    cvm_index: dict[str, list[dict[str, Any]]] | None = None,
    ri_index: dict[str, dict[str, Any]] | None = None,
    wave: str = "B45",
    stamp: str,
    sample_limit: int = 25,
) -> dict[str, Any]:
    if cvm_index is None or ri_index is None:
        cvm_index, ri_index = load_sidecar_indices_for_inventory(inv)
    documents = load_candidate_documents_from_inventory(inv, cvm_index=cvm_index, ri_index=ri_index)
    doc_by_id = {d.record_id: d for d in documents}
    title_drifts: list[dict[str, Any]] = []
    metadata_drifts: list[dict[str, Any]] = []
    frozen_drifts: list[dict[str, Any]] = []
    for job in inv.get("jobs") or []:
        for doc in (job.get("dedupe_merge") or {}).get("reconciled_documents") or []:
            if str(doc.get("terminal_disposition") or "") != "eligible_proven":
                continue
            rid = str(doc.get("record_id") or "")
            cand = doc_by_id.get(rid)
            if not cand:
                continue
            inv_title = str(doc.get("titulo") or doc.get("title") or "").strip()
            if inv_title and cand.titulo and inv_title != cand.titulo:
                title_drifts.append(
                    {"record_id": rid, "inventory_title": inv_title[:120], "resolved_title": cand.titulo[:120]}
                )
            inv_pub = str(doc.get("data") or doc.get("publication_date") or "")[:10]
            cand_pub = str(cand.data or cand.publication_day_view or "")[:10]
            if inv_pub and cand_pub and inv_pub != cand_pub:
                metadata_drifts.append({"record_id": rid, "inventory_date": inv_pub, "resolved_date": cand_pub})
            inv_frozen = doc.get("frozen_text_sha256")
            if inv_frozen:
                computed = frozen_text_sha256(cand.titulo, cand.noticia)
                if computed != inv_frozen:
                    frozen_drifts.append({"record_id": rid, "inventory_frozen": inv_frozen, "computed_frozen": computed})
    def _sample(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return items[:sample_limit]

    return {
        "schema_version": "source_artifact_provenance_drift_v1",
        "wave": wave,
        "stamp": stamp,
        "title_drift_count": len(title_drifts),
        "metadata_drift_count": len(metadata_drifts),
        "frozen_text_drift_count": len(frozen_drifts),
        "title_drift_samples": _sample(title_drifts),
        "metadata_drift_samples": _sample(metadata_drifts),
        "frozen_text_drift_samples": _sample(frozen_drifts),
    }


def build_provenance_validation_artifact(inv: dict[str, Any]) -> dict[str, Any]:
    rows = build_campaign_run_provenance_rows(inv)
    missing_sidecars = [
        sc["relative_path"]
        for row in rows
        for sc in row.get("sidecars") or []
        if sc.get("availability_status") != "available"
    ]
    return {
        "run_rows_enumerated": len(rows),
        "missing_sidecar_paths_count": len(missing_sidecars),
        "missing_sidecar_samples": missing_sidecars[:20],
        "resolver_alignment": "load_sidecar_indices_for_inventory+default_sidecar_path",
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