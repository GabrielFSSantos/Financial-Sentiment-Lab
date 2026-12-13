"""Evidência estrutural CVM a partir de sidecars por run (document_meta JSONL)."""

from __future__ import annotations

import hashlib
import json
import re
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Iterator, Mapping

from modules.scrapers import PROJECT_ROOT
from modules.scrapers.benchmark.cvm_identity import record_id_from_stable_id
from modules.scrapers.schema.document_meta import default_sidecar_path


@dataclass(frozen=True)
class SidecarLineError:
    path: str
    line_number: int
    error_type: str


_SIDECAR_PARSE_ERRORS: list[SidecarLineError] = []


def load_sidecar_parse_errors() -> list[SidecarLineError]:
    return list(_SIDECAR_PARSE_ERRORS)


def _iter_sidecar_lines(path: Path) -> Iterator[dict[str, Any]]:
    if not path.is_file():
        return
    rel = path.relative_to(PROJECT_ROOT).as_posix()
    with path.open(encoding="utf-8") as handle:
        for line_no, line in enumerate(handle, start=1):
            line = line.strip()
            if not line:
                continue
            try:
                payload = json.loads(line)
            except json.JSONDecodeError:
                _SIDECAR_PARSE_ERRORS.append(
                    SidecarLineError(path=rel, line_number=line_no, error_type="json_decode")
                )
                continue
            if isinstance(payload, dict):
                yield payload


def _sidecar_has_raw_capture(meta: Mapping[str, Any]) -> bool:
    raw_sha = str(meta.get("raw_sha256") or "").strip()
    if re.fullmatch(r"[a-f0-9]{64}", raw_sha):
        return True
    ext = meta.get("extraction") or {}
    if isinstance(ext, dict):
        ext_raw = str(ext.get("raw_sha256") or "").strip()
        if re.fullmatch(r"[a-f0-9]{64}", ext_raw):
            return True
    return False


def _rank_sidecar_candidate(
    meta: dict[str, Any],
    *,
    run_id: str,
    body_text_sha256: str | None,
) -> tuple[int, str]:
    same_run = str(meta.get("_sidecar_run_id")) == run_id
    rank = 0 if same_run else 2
    ext = meta.get("extraction") or {}
    st = str(ext.get("extraction_status") or ext.get("status") or "").lower()
    if st == "complete":
        rank -= 1
    if _sidecar_has_raw_capture(meta):
        rank -= 3
    side_hash = str(meta.get("text_sha256") or "").strip()
    if body_text_sha256:
        if side_hash and side_hash == body_text_sha256:
            rank -= 2
        elif side_hash and side_hash != body_text_sha256:
            rank += 10
    protocol = str(meta.get("protocol") or "").strip()
    if protocol:
        rank -= 0  # tie-breaker applied in sort key below
    return rank, side_hash


def load_site_sidecar_index(
    *,
    campaign_id: str,
    site_key: str,
    run_ids: set[str] | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """Índice record_id → entradas de sidecar para um site (ex.: cvm_ipe, arsesp)."""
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

    sidecar_glob = f"*/{site_key}_document_meta.jsonl"
    candidates: list[Path] = []
    if run_ids:
        for rid in sorted(run_ids):
            candidates.append(
                default_sidecar_path(campaign=campaign_id, site_key=site_key, run_id=rid)
            )
    else:
        candidates = list(meta_root.glob(sidecar_glob))

    for path in candidates:
        if not path.is_file():
            continue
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


def load_cvm_quarantine_recoverable_index(
    *,
    campaign_id: str,
    run_ids: set[str] | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """Quarentena com bytes locais e extração parcial — candidatos a recuperação dirigida."""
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
                default_sidecar_path(campaign=campaign_id, site_key="cvm_ipe", run_id=rid)
            )
    else:
        candidates = list(meta_root.glob("*/cvm_ipe_document_meta.jsonl"))

    for path in candidates:
        if not path.is_file():
            continue
        run_id = path.parent.name
        for row in _iter_sidecar_lines(path):
            rec_id = str(row.get("record_id") or "").strip()
            if not rec_id.startswith("quarantine_"):
                continue
            if not row.get("quarantine"):
                continue
            ext = row.get("extraction") or {}
            st = str(ext.get("extraction_status") or ext.get("status") or "").lower()
            raw_sha = str(row.get("raw_sha256") or ext.get("raw_sha256") or "").strip()
            if not raw_sha or st not in {"partial", "failed", "error", "ocr_pending", "ocr_required"}:
                continue
            enriched = dict(row)
            enriched["_sidecar_path"] = path.relative_to(PROJECT_ROOT).as_posix()
            enriched["_sidecar_run_id"] = run_id
            enriched["_quarantine_recoverable_evidence_path"] = enriched["_sidecar_path"]
            by_record[rec_id].append(enriched)
    return dict(by_record)


def load_regulator_sidecar_index(
    *,
    campaign_id: str,
    site_keys: Iterable[str],
    run_ids: set[str] | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """Sidecars de órgãos reguladores (InstitutionalPublicScraper)."""
    merged: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for site_key in site_keys:
        partial = load_site_sidecar_index(
            campaign_id=campaign_id, site_key=site_key, run_ids=run_ids
        )
        for rec_id, entries in partial.items():
            merged[rec_id].extend(entries)
    return dict(merged)


def load_cvm_sidecar_index(
    *,
    campaign_id: str,
    run_ids: set[str] | None = None,
    reset_parse_errors: bool = True,
) -> dict[str, list[dict[str, Any]]]:
    """Índice record_id → entradas de sidecar (pode haver mais de uma run)."""
    global _SIDECAR_PARSE_ERRORS
    if reset_parse_errors:
        _SIDECAR_PARSE_ERRORS = []
    return load_site_sidecar_index(
        campaign_id=campaign_id, site_key="cvm_ipe", run_ids=run_ids
    )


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

    ranked = sorted(
        entries,
        key=lambda m: (
            _rank_sidecar_candidate(m, run_id=run_id, body_text_sha256=body_text_sha256)[0],
            str(m.get("protocol") or ""),
            str(m.get("_sidecar_run_id") or ""),
        ),
    )
    pool = [e for e in ranked if str(e.get("_sidecar_run_id")) == run_id]
    if pool:
        if not _sidecar_has_raw_capture(pool[0]) and any(_sidecar_has_raw_capture(e) for e in ranked):
            pool = ranked
    else:
        pool = ranked

    # detect hash conflicts among pool
    if body_text_sha256:
        hashes = {
            str(e.get("text_sha256") or "").strip()
            for e in pool
            if str(e.get("text_sha256") or "").strip()
        }
        if len(hashes) > 1:
            return None, "text_sha256_conflict"
        if hashes and body_text_sha256 not in hashes:
            return None, "text_sha256_conflict"

    chosen = pool[0]
    if len(pool) > 1:
        proto = str(chosen.get("protocol") or "")
        if any(str(e.get("protocol") or "") != proto for e in pool[1:]):
            return None, "sidecar_identity_conflict"

    same_run = str(chosen.get("_sidecar_run_id")) == run_id
    method = "record_id_sidecar_same_run" if same_run else "record_id_sidecar_other_run"
    if body_text_sha256:
        side_hash = str(chosen.get("text_sha256") or "").strip()
        if not side_hash:
            return None, "text_sha256_missing_on_sidecar"
        if side_hash != body_text_sha256:
            return None, "text_sha256_conflict"
    stable = str(chosen.get("stable_id") or "").strip()
    if stable:
        expected = record_id_from_stable_id(stable)
        if expected != rid:
            return None, "stable_id_record_mismatch"
    return chosen, method


_SHA256_RE = re.compile(r"^[a-f0-9]{64}$")


def _sha256_field_valid(value: str) -> bool:
    return bool(_SHA256_RE.match(str(value or "").strip()))


def _page_index_from_item(item: Mapping[str, Any]) -> int | None:
    """``index`` é o campo do ``PdfExtractResult.to_meta()``; ``page_index`` é legado."""
    raw_index = item.get("index")
    raw_legacy = item.get("page_index")
    if raw_index is not None and raw_legacy is not None:
        try:
            if int(raw_index) != int(raw_legacy):
                return None
        except (TypeError, ValueError):
            return None
    chosen = raw_index if raw_index is not None else raw_legacy
    if chosen is None:
        return None
    try:
        return int(chosen)
    except (TypeError, ValueError):
        return None


def _pdf_page_indices_consistent(ext: dict[str, Any]) -> bool:
    page_count = int(ext.get("page_count") or 0)
    if page_count < 1:
        return False
    pages = ext.get("pages")
    if not isinstance(pages, list) or len(pages) < page_count:
        return False
    indices: list[int] = []
    for item in pages:
        if not isinstance(item, dict):
            return False
        idx = _page_index_from_item(item)
        if idx is None:
            return False
        indices.append(idx)
    if len(indices) != page_count:
        return False
    if len(set(indices)) != len(indices):
        return False
    observed = set(indices)
    zero_based = set(range(page_count))
    one_based = set(range(1, page_count + 1))
    return observed == zero_based or observed == one_based


def _regulator_sidecar_evidence_complete(meta: dict[str, Any]) -> bool:
    """PDF ou HTML institucional: extração completa + hashes alinhados ao contrato B.27."""
    ext = meta.get("extraction") or {}
    st = str(ext.get("extraction_status") or ext.get("status") or "").lower()
    if st != "complete":
        return False
    raw_sha = str(meta.get("raw_sha256") or ext.get("raw_sha256") or "").strip()
    text_sha = str(meta.get("text_sha256") or ext.get("text_sha256") or "").strip()
    if not _sha256_field_valid(raw_sha) or not _sha256_field_valid(text_sha):
        return False
    content_type = str(ext.get("content_type") or meta.get("content_type") or "").lower()
    if "html" in content_type:
        return True
    if not _pdf_page_indices_consistent(ext):
        return False
    page_count = int(ext.get("page_count") or meta.get("page_count") or 0)
    return page_count >= 1


def structural_status_from_regulator_sidecar(meta: dict[str, Any] | None) -> str:
    """Mapeia sidecar document_meta institucional para status do inventário B.27+."""
    if not meta:
        return "institutional_regulator_unverified"
    base = structural_status_from_sidecar(meta)
    if base != "pdf_complete_sidecar":
        if base == "pdf_sidecar_unlinked":
            return "institutional_regulator_unverified"
        return base
    if not _regulator_sidecar_evidence_complete(meta):
        return "institutional_regulator_sidecar_incomplete"
    ext = meta.get("extraction") or {}
    content_type = str(ext.get("content_type") or meta.get("content_type") or "").lower()
    if "html" in content_type:
        return "institutional_regulator_html_complete"
    return "institutional_regulator_document_complete"


def structural_status_from_sidecar(meta: dict[str, Any] | None) -> str:
    if not meta:
        return "pdf_sidecar_unlinked"
    if meta.get("directed_recovery"):
        disp = str(meta.get("directed_recovery_disposition") or "")
        if disp == "recovery_incomplete":
            return "pdf_directed_recovery_incomplete"
        ext = meta.get("extraction") or {}
        st = str(ext.get("extraction_status") or ext.get("status") or "").lower()
        if st != "complete":
            return "pdf_directed_recovery_incomplete"
    if meta.get("quarantine"):
        ext = meta.get("extraction") or {}
        st = str(ext.get("extraction_status") or ext.get("status") or "quarantine")
        return f"pdf_quarantine_{st}"
    ext = meta.get("extraction") or {}
    st = str(ext.get("extraction_status") or ext.get("status") or "").lower()
    if st == "complete":
        raw_sha = str(meta.get("raw_sha256") or ext.get("raw_sha256") or "").strip()
        text_sha = str(meta.get("text_sha256") or ext.get("text_sha256") or "").strip()
        if raw_sha and text_sha:
            return "pdf_complete_sidecar"
        return "pdf_sidecar_incomplete_hashes"
    if st in {"partial", "ocr_pending"}:
        return "pdf_partial_sidecar"
    if st:
        return f"pdf_sidecar_{st}"
    return "pdf_sidecar_unknown"


def text_sha256_from_body(body: str) -> str:
    return hashlib.sha256((body or "").encode("utf-8")).hexdigest()