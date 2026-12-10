"""Evidência documental Sabesp RI via sidecars sabesp_ri_document_meta.jsonl."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from modules.scrapers import PROJECT_ROOT
from modules.scrapers.schema.document_meta import default_sidecar_path


def load_ri_sidecar_index(
    *,
    campaign_id: str,
    run_ids: set[str] | None = None,
) -> dict[str, dict[str, Any]]:
    """record_id -> meta (preferência por run_id quando duplicado)."""
    index: dict[str, dict[str, Any]] = {}
    if run_ids is None:
        from modules.scrapers.benchmark.cvm_sidecar_evidence import load_site_sidecar_index

        by_record = load_site_sidecar_index(
            campaign_id=campaign_id, site_key="sabesp_ri", run_ids=None
        )
        for rid, entries in by_record.items():
            for meta in entries:
                if not isinstance(meta, dict):
                    continue
                run_id = str(meta.get("_sidecar_run_id") or "")
                _merge_ri_sidecar_meta(index, rid, meta, run_id)
        return index

    for run_id in sorted(run_ids):
        path = default_sidecar_path(campaign=campaign_id, site_key="sabesp_ri", run_id=run_id)
        if not path.is_file():
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                meta = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(meta, dict):
                continue
            rid = str(meta.get("record_id") or "").strip()
            if not rid or rid.startswith("quarantine_"):
                continue
            meta = dict(meta)
            meta["_sidecar_run_id"] = run_id
            _merge_ri_sidecar_meta(index, rid, meta, run_id)
    return index


def _merge_ri_sidecar_meta(
    index: dict[str, dict[str, Any]],
    rid: str,
    meta: dict[str, Any],
    run_id: str,
) -> None:
    prev = index.get(rid)
    if prev is not None:
        prev_hash = str(prev.get("text_sha256") or "").strip()
        new_hash = str(meta.get("text_sha256") or "").strip()
        if prev_hash and new_hash and prev_hash != new_hash:
            conflict = {
                **prev,
                "sidecar_identity_conflict": True,
                "conflict_with_run_id": run_id,
            }
            index[rid] = conflict
            return
        if (
            str(prev.get("_sidecar_run_id") or "") != run_id
            and prev_hash
            and new_hash
            and prev_hash == new_hash
        ):
            return
    if prev is None or str(prev.get("_sidecar_run_id")) != run_id:
        index[rid] = meta


def structural_status_from_ri_meta(meta: dict[str, Any] | None) -> str:
    if not meta:
        return "institutional_ri_unlinked"
    ext = meta.get("extraction") or {}
    st = str(ext.get("extraction_status") or "").lower()
    if st == "complete":
        return "institutional_ri_document_complete"
    if "partial" in st:
        return "institutional_ri_partial"
    return "institutional_ri_meta_incomplete"


def link_ri_csv_row(
    *,
    record_id: str,
    run_id: str,
    sidecar_index: dict[str, dict[str, Any]],
    body_text_sha256: str | None,
) -> tuple[dict[str, Any] | None, str]:
    meta = sidecar_index.get(record_id)
    if meta is None:
        return None, "ri_sidecar_missing"
    if meta.get("sidecar_identity_conflict"):
        return None, "ri_sidecar_identity_conflict"
    if str(meta.get("_sidecar_run_id") or "") != run_id:
        return meta, "ri_sidecar_run_mismatch"
    side_hash = str(meta.get("text_sha256") or "").strip()
    if body_text_sha256 and side_hash and side_hash != body_text_sha256:
        return meta, "text_sha256_conflict"
    structural = structural_status_from_ri_meta(meta)
    if structural == "institutional_ri_document_complete":
        return meta, "ri_document_meta_same_run"
    return meta, "ri_document_meta_incomplete"