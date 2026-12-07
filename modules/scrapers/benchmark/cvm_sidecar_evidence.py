"""Evidência estrutural CVM a partir de sidecars por run (document_meta JSONL)."""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from pathlib import Path
from typing import Any

from modules.scrapers import PROJECT_ROOT
from modules.scrapers.schema.document_meta import default_sidecar_path


def _iter_sidecar_lines(path: Path):
    if not path.is_file():
        return
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                yield json.loads(line)
            except json.JSONDecodeError:
                continue


def load_cvm_sidecar_index(
    *,
    campaign_id: str,
    run_ids: set[str] | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """Índice record_id → entradas de sidecar (pode haver mais de uma run)."""
    by_record: dict[str, list[dict[str, Any]]] = defaultdict(list)
    meta_root = (
        PROJECT_ROOT
        / "outputs"
        / "campaigns"
        / campaign_id
        / "scrape"
        / "meta"
        / "runs"
    )
    if not meta_root.is_dir():
        return by_record

    candidates: list[Path] = []
    if run_ids:
        for rid in sorted(run_ids):
            candidates.append(
                default_sidecar_path(
                    campaign=campaign_id, site_key="cvm_ipe", run_id=rid
                )
            )
    else:
        candidates = list(meta_root.glob("*/cvm_ipe_document_meta.jsonl"))

    for path in candidates:
        run_id = path.parent.name
        for row in _iter_sidecar_lines(path):
            rec_id = str(row.get("record_id") or "").strip()
            if not rec_id or rec_id.startswith("quarantine_"):
                continue
            enriched = dict(row)
            enriched["_sidecar_path"] = path.relative_to(PROJECT_ROOT).as_posix()
            enriched["_sidecar_run_id"] = run_id
            by_record[rec_id].append(enriched)
    return by_record


def link_csv_row_to_sidecar(
    *,
    record_id: str,
    run_id: str,
    sidecar_index: dict[str, list[dict[str, Any]]],
    body_text_sha256: str | None = None,
) -> tuple[dict[str, Any] | None, str]:
    rid = (record_id or "").strip()
    if not rid:
        return None, "unlinked"
    entries = sidecar_index.get(rid) or []
    if not entries:
        return None, "sidecar_missing"
    preferred = [e for e in entries if str(e.get("_sidecar_run_id")) == run_id]
    pool = preferred or entries
    if len(pool) > 1 and run_id:
        pool = preferred
    chosen = pool[0]
    if body_text_sha256:
        side_hash = str(chosen.get("text_sha256") or "").strip()
        if side_hash and side_hash != body_text_sha256:
            return None, "text_sha256_conflict"
    method = "record_id_sidecar_same_run" if preferred else "record_id_sidecar_other_run"
    return chosen, method


def structural_status_from_sidecar(meta: dict[str, Any] | None) -> str:
    if not meta:
        return "pdf_sidecar_unlinked"
    if meta.get("quarantine"):
        ext = meta.get("extraction") or {}
        st = str(ext.get("extraction_status") or ext.get("status") or "quarantine")
        return f"pdf_quarantine_{st}"
    ext = meta.get("extraction") or {}
    st = str(ext.get("extraction_status") or ext.get("status") or "").lower()
    if st == "complete":
        return "pdf_complete_sidecar"
    if st in {"partial", "ocr_pending"}:
        return "pdf_partial_sidecar"
    if st:
        return f"pdf_sidecar_{st}"
    return "pdf_sidecar_unknown"


def text_sha256_from_body(body: str) -> str:
    return hashlib.sha256((body or "").encode("utf-8")).hexdigest()