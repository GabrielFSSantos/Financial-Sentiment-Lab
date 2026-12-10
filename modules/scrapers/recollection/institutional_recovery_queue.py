"""Reconciliação documental CVM/RI — evidências vs fila acionável."""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Mapping

from modules.scrapers import PROJECT_ROOT
from modules.scrapers.benchmark.cvm_sidecar_evidence import (
    load_cvm_quarantine_recoverable_index,
    load_cvm_sidecar_index,
    structural_status_from_sidecar,
)
from modules.datasets.p8_ri_evidence import (
    load_ri_sidecar_index,
    structural_status_from_ri_meta,
)

_INSTITUTIONAL_SOURCES = frozenset({"cvm_ipe", "sabesp_ri"})
_COMPLETE_SIDEcar_STATUSES = frozenset(
    {
        "pdf_complete_sidecar",
        "institutional_ri_document_complete",
        "institutional_regulator_document_complete",
        "institutional_regulator_html_complete",
    }
)


def _nested_extraction(meta: Mapping[str, Any]) -> dict[str, Any]:
    ext = meta.get("extraction")
    return ext if isinstance(ext, dict) else {}


def _sha256_file(path: Path) -> str | None:
    if not path.is_file():
        return None
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _identity_key(source: str, meta: Mapping[str, Any]) -> str:
    if source == "cvm_ipe":
        url = str(meta.get("url") or "")
        proto_num = re.search(r"numProtocolo=(\d+)", url, flags=re.IGNORECASE)
        if proto_num:
            return f"{source}::num_protocolo::{proto_num.group(1)}"
        protocol = str(meta.get("protocol") or "").strip()
        if protocol:
            return f"{source}::protocol::{protocol}"
    rid = str(meta.get("record_id") or "").strip()
    if rid and not rid.startswith("quarantine_"):
        return f"{source}::{rid}"
    stable = str(meta.get("stable_id") or "").strip()
    if stable:
        return f"{source}::stable::{stable}"
    protocol = str(meta.get("protocol") or "").strip()
    if protocol:
        return f"{source}::protocol::{protocol}"
    return f"{source}::anon::{hashlib.sha256(json.dumps(dict(meta), sort_keys=True).encode()).hexdigest()[:16]}"


def _scientific_exclusion_reason(meta: Mapping[str, Any]) -> str | None:
    """Motivo explícito de exclusão científica — quarentena operacional não basta."""
    for key in (
        "scientific_exclusion_reason",
        "scientifically_excluded_reason",
        "quarantine_scientific_reason",
    ):
        reason = str(meta.get(key) or "").strip()
        if reason:
            return reason
    if meta.get("scientifically_excluded") is True:
        reason = str(meta.get("failure_reason") or meta.get("quarantine_reason") or "").strip()
        if reason:
            return reason
    return None


def _resolve_publication_provenance(
    *,
    source: str,
    meta: Mapping[str, Any],
) -> dict[str, Any]:
    """Vincula data pública apenas com evidência explícita no meta/sidecar."""
    if meta.get("publication_date"):
        return {
            "publication_date": str(meta.get("publication_date"))[:10],
            "publication_timestamp": meta.get("publication_timestamp"),
            "publication_timezone": meta.get("publication_timezone"),
            "publication_date_source": meta.get("publication_date_source")
            or "sidecar_publication_date",
            "publication_evidence": meta.get("publication_evidence"),
            "publication_status": meta.get("publication_status") or "proven",
        }
    if source == "cvm_ipe":
        delivery = str(meta.get("delivery_date") or "").strip()
        if len(delivery) >= 10:
            return {
                "publication_date": delivery[:10],
                "publication_timestamp": None,
                "publication_timezone": None,
                "publication_date_source": "cvm_sidecar_delivery_date",
                "publication_evidence": "delivery_date",
                "publication_status": "proven",
            }
    if source == "sabesp_ri":
        published = str(meta.get("published_at_utc") or meta.get("published_at") or "").strip()
        if published:
            day = published[:10]
            if len(day) == 10 and day[4] == "-":
                return {
                    "publication_date": day,
                    "publication_timestamp": published,
                    "publication_timezone": "UTC" if "utc" in str(meta.get("published_at_utc") or "").lower() else None,
                    "publication_date_source": "sabesp_ri_api_published_at",
                    "publication_evidence": "published_at_utc",
                    "publication_status": "proven",
                }
    csv_data = str(meta.get("csv_data") or "").strip()
    if csv_data and len(csv_data) >= 10 and csv_data[4] == "-":
        return {
            "publication_date": csv_data[:10],
            "publication_timestamp": None,
            "publication_timezone": None,
            "publication_date_source": "csv_data_field",
            "publication_evidence": "csv_data",
            "publication_status": "proven",
        }
    return {
        "publication_date": None,
        "publication_timestamp": None,
        "publication_timezone": None,
        "publication_date_source": None,
        "publication_evidence": None,
        "publication_status": "unknown",
    }


def classify_institutional_disposition(*, source: str, meta: Mapping[str, Any]) -> str:
    """Classifica disposição sem presumir recovery_incomplete por ausência de campo."""
    sci_reason = _scientific_exclusion_reason(meta)
    if sci_reason:
        return "scientifically_excluded"
    if source == "sabesp_ri":
        structural = structural_status_from_ri_meta(dict(meta))
    else:
        structural = structural_status_from_sidecar(dict(meta))
    if structural in _COMPLETE_SIDEcar_STATUSES:
        return "already_valid"
    ext = _nested_extraction(meta)
    st = str(ext.get("extraction_status") or ext.get("status") or "").lower()
    if st == "complete" and structural == "pdf_complete_sidecar":
        return "already_valid"
    if meta.get("quarantine") and st == "complete":
        if structural in _COMPLETE_SIDEcar_STATUSES:
            return "already_valid"
    if meta.get("ocr_required") or st in {"ocr_pending", "ocr_required"}:
        return "recoverable_ocr"
    raw_sha = str(meta.get("raw_sha256") or ext.get("raw_sha256") or "").strip()
    if st in {"partial", "failed", "error"} and raw_sha:
        return "recoverable_parsing"
    if meta.get("quarantine") and st in {"partial", "ocr_pending", "failed", "error"}:
        if raw_sha:
            return "recoverable_parsing" if st != "ocr_pending" else "recoverable_ocr"
        url = str(meta.get("url") or "").strip()
        if url:
            return "recoverable_fetch"
    url = str(meta.get("url") or "").strip()
    if url and st not in {"complete"}:
        return "recoverable_fetch"
    if not url and not raw_sha and not st:
        return "insufficient_evidence"
    if meta.get("directed_recovery") and str(meta.get("directed_recovery_disposition") or "") == "recovery_incomplete":
        return "recovery_pending"
    if meta.get("quarantine"):
        qreason = str(meta.get("quarantine_reason") or ext.get("failure_reason") or "").strip()
        if qreason and not raw_sha and not url:
            return "insufficient_evidence"
        return "recovery_pending"
    if st:
        return "recovery_pending"
    return "insufficient_evidence"


def _meta_snapshot(
    *,
    source: str,
    meta: dict[str, Any],
    run_id: str,
) -> dict[str, Any]:
    ext = _nested_extraction(meta)
    pdf_raw = str(meta.get("pdf_path") or meta.get("document_path") or "").strip()
    pdf_path = Path(pdf_raw) if pdf_raw else Path()
    if pdf_raw and not pdf_path.is_absolute():
        pdf_path = PROJECT_ROOT / pdf_raw
    disp = classify_institutional_disposition(source=source, meta=meta)
    pub = _resolve_publication_provenance(source=source, meta=meta)
    sci_reason = _scientific_exclusion_reason(meta)
    return {
        "source": source,
        "record_id": meta.get("record_id"),
        "stable_id": meta.get("stable_id"),
        "protocol": meta.get("protocol"),
        "num_protocolo": meta.get("num_protocolo"),
        "url": meta.get("url"),
        "publication_date": pub.get("publication_date"),
        "publication_timestamp": pub.get("publication_timestamp"),
        "publication_timezone": pub.get("publication_timezone"),
        "publication_date_source": pub.get("publication_date_source"),
        "publication_evidence": pub.get("publication_evidence"),
        "publication_status": pub.get("publication_status"),
        "original_run_id": run_id,
        "related_run_ids": [run_id],
        "raw_sha256": meta.get("raw_sha256") or ext.get("raw_sha256") or _sha256_file(pdf_path),
        "text_sha256": meta.get("text_sha256") or ext.get("text_sha256"),
        "extraction_status": ext.get("extraction_status") or ext.get("status"),
        "integrity_status": meta.get("integrity_status")
        or (
            structural_status_from_sidecar(meta)
            if source == "cvm_ipe"
            else structural_status_from_ri_meta(meta)
        ),
        "failure_reason": ext.get("failure_reason") or meta.get("failure_reason"),
        "page_count": ext.get("page_count") or meta.get("page_count"),
        "scanned_pages": ext.get("scanned_pages") or meta.get("scanned_pages"),
        "ocr_required": meta.get("ocr_required") or ext.get("ocr_required"),
        "local_bytes_available": pdf_path.is_file(),
        "proposed_recovery": meta.get("recovery_hint")
        or ("ri_directed_fetch" if source == "sabesp_ri" else "directed_protocol"),
        "current_disposition": disp,
        "scientific_exclusion_reason": sci_reason,
        "quarantine_flag": bool(meta.get("quarantine")),
        "_evidence_key": f"{run_id}|{meta.get('record_id') or meta.get('stable_id')}|{meta.get('protocol')}",
        "quarantine_recoverable_evidence_path": meta.get("_quarantine_recoverable_evidence_path"),
    }


def _merge_identity_group(rows: list[dict[str, Any]]) -> dict[str, Any]:
    ranked = sorted(
        rows,
        key=lambda r: (
            0 if r.get("current_disposition") == "already_valid" else 1,
            1 if str(r.get("record_id") or "").startswith("quarantine_") else 0,
            str(r.get("extraction_status") or ""),
            str(r.get("original_run_id") or ""),
        ),
    )
    base = dict(ranked[0])
    for row in rows:
        qpath = row.get("quarantine_recoverable_evidence_path")
        if qpath and not base.get("quarantine_recoverable_evidence_path"):
            base["quarantine_recoverable_evidence_path"] = qpath
    base["related_run_ids"] = sorted({str(r.get("original_run_id") or "") for r in rows if r.get("original_run_id")})
    base["duplicate_evidence_count"] = max(0, len(rows) - 1)
    if len(rows) > 1:
        dispositions = {str(r.get("current_disposition") or "") for r in rows}
        if len(dispositions) > 1:
            base["disposition_conflict"] = True
    return base


def _iter_sidecar_metas(
    index: Mapping[str, Any],
    *,
    list_value: bool,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for _key, value in index.items():
        if list_value:
            if not isinstance(value, list):
                continue
            for meta in value:
                if isinstance(meta, dict):
                    rows.append(meta)
        elif isinstance(value, dict):
            rows.append(value)
    return rows


def build_institutional_recovery_payload(
    *,
    campaign_id: str = "sabesp_expansao_2026",
    run_ids: set[str] | None = None,
    prior_evidence_count: int | None = None,
    prior_wave_stats: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Gera inventário de evidências e fila acionável reconciliada."""
    cvm_index = load_cvm_sidecar_index(campaign_id=campaign_id, run_ids=run_ids)
    ri_index = load_ri_sidecar_index(campaign_id=campaign_id, run_ids=run_ids)
    quarantine_index = load_cvm_quarantine_recoverable_index(
        campaign_id=campaign_id, run_ids=run_ids
    )

    evidence_rows: list[dict[str, Any]] = []
    seen_evidence: set[str] = set()
    for source, index, list_value in (
        ("cvm_ipe", cvm_index, True),
        ("sabesp_ri", ri_index, False),
        ("cvm_ipe", quarantine_index, True),
    ):
        for meta in _iter_sidecar_metas(index, list_value=list_value):
            run_id = str(meta.get("_sidecar_run_id") or "")
            if run_ids is not None and run_id and run_id not in run_ids:
                continue
            key = f"{source}|{run_id}|{meta.get('record_id')}|{meta.get('protocol')}"
            if key in seen_evidence:
                continue
            seen_evidence.add(key)
            snap = _meta_snapshot(source=source, meta=meta, run_id=run_id)
            evidence_rows.append(snap)

    by_identity: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in evidence_rows:
        ident = _identity_key(str(row.get("source") or ""), row)
        by_identity[ident].append(row)

    reconciled_identities = [_merge_identity_group(group) for group in by_identity.values()]
    disposition_ctr = Counter(str(r.get("current_disposition") or "") for r in reconciled_identities)
    actionable = [
        r
        for r in reconciled_identities
        if str(r.get("current_disposition") or "")
        in {
            "recoverable_ocr",
            "recoverable_fetch",
            "recoverable_parsing",
            "recovery_pending",
        }
    ]
    duplicate_evidence = sum(int(r.get("duplicate_evidence_count") or 0) for r in reconciled_identities)

    wave_comparison: dict[str, Any] = {}
    if prior_wave_stats:
        for wave_key, stats in prior_wave_stats.items():
            if isinstance(stats, Mapping):
                wave_comparison[wave_key] = {
                    "evidence_observations": stats.get("evidence_observations")
                    or stats.get("document_count"),
                    "identities_reconciled": stats.get("identities_reconciled"),
                    "actionable_queue_count": stats.get("actionable_queue_count")
                    or stats.get("actionable"),
                }

    reconciliation = {
        "prior_b36_evidence_entries": prior_evidence_count,
        "wave_comparison": wave_comparison or None,
        "evidence_observations": len(evidence_rows),
        "cvm_identities": sum(
            1
            for r in reconciled_identities
            if str(r.get("source") or "") == "cvm_ipe"
        ),
        "ri_identities": sum(
            1
            for r in reconciled_identities
            if str(r.get("source") or "") == "sabesp_ri"
        ),
        "identities_reconciled": len(reconciled_identities),
        "duplicate_evidence_rows": duplicate_evidence,
        "already_valid": disposition_ctr.get("already_valid", 0),
        "scientifically_excluded": disposition_ctr.get("scientifically_excluded", 0),
        "insufficient_evidence": disposition_ctr.get("insufficient_evidence", 0),
        "recoverable_ocr": disposition_ctr.get("recoverable_ocr", 0),
        "recoverable_fetch": disposition_ctr.get("recoverable_fetch", 0),
        "recoverable_parsing": disposition_ctr.get("recoverable_parsing", 0),
        "recovery_pending": disposition_ctr.get("recovery_pending", 0),
        "actionable_queue_count": len(actionable),
        "disposition_counts": dict(disposition_ctr),
    }

    return {
        "schema_version": "institutional_document_recovery_queue_v2",
        "campaign_id": campaign_id,
        "evidence_inventory": evidence_rows,
        "reconciled_identities": reconciled_identities,
        "actionable_documents": actionable,
        "reconciliation": reconciliation,
    }


def build_quarantine_reconciliation_records(
    reconciled_identities: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Reconciliação item a item dos registros com prefixo quarantine_ ou flag de quarentena."""
    rows: list[dict[str, Any]] = []
    for ident in reconciled_identities:
        rid = str(ident.get("record_id") or "")
        if not rid.startswith("quarantine_") and not ident.get("quarantine_flag"):
            continue
        rows.append(
            {
                "record_id": rid,
                "stable_id": ident.get("stable_id"),
                "protocol": ident.get("protocol"),
                "num_protocolo": ident.get("num_protocolo"),
                "url": ident.get("url"),
                "original_run_id": ident.get("original_run_id"),
                "raw_sha256": ident.get("raw_sha256"),
                "extraction_status": ident.get("extraction_status"),
                "integrity_status": ident.get("integrity_status"),
                "local_bytes_available": ident.get("local_bytes_available"),
                "current_disposition": ident.get("current_disposition"),
                "scientific_exclusion_reason": ident.get("scientific_exclusion_reason"),
                "publication_date": ident.get("publication_date"),
                "publication_status": ident.get("publication_status"),
                "disposition_conflict": ident.get("disposition_conflict"),
                "duplicate_evidence_count": ident.get("duplicate_evidence_count"),
                "quarantine_recoverable_evidence_path": ident.get(
                    "quarantine_recoverable_evidence_path"
                ),
                "proposed_recovery": ident.get("proposed_recovery"),
            }
        )
    return rows