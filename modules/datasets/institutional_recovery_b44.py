"""Recuperação institucional — fila real B.39, sem preenchimento sintético."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from modules.datasets.institutional_pdf_resolution import (
    ResolvedInstitutionalPdf,
    resolve_local_pdf_path,
    verify_expected_byte_sha,
)
from modules.datasets.pdf_runtime_validation import merged_ocr_probe_for_recovery
from modules.scrapers import PROJECT_ROOT
from modules.scrapers.core.pdf import PdfExtractionStatus, PdfPageStatus, extract_pdf_text

PROTOCOL_984465_RECORD = "cvm_ipe_5c5159c52c5a"
PROTOCOL_984465_BYTE_SHA = "fd9c08d1e026d750a06d4c8e8cc6680c695f641dc2f1832920f91cc6a0c20172"
PRIORITY_QUARANTINE_RECORD = "quarantine_ipe_01444327122023010452871297_1"
QUEUE_B39 = PROJECT_ROOT / "docs/research_trail/institutional_document_recovery_queue_b39_20261210.json"

SYNTHETIC_RECORD_PREFIXES = ("pending_fill_",)
SYNTHETIC_FAILURE_CATEGORIES = frozenset({"inventory_queue_reference"})

_EXTRACTION_TO_RESULT = {
    PdfExtractionStatus.COMPLETE: "native_text_complete",
    PdfExtractionStatus.PARTIAL: "native_text_partial",
    PdfExtractionStatus.OCR_PENDING: "ocr_pending",
    PdfExtractionStatus.ENCRYPTED: "pdf_encrypted",
    PdfExtractionStatus.CORRUPT: "pdf_corrupt",
    PdfExtractionStatus.NON_PDF: "not_pdf",
    PdfExtractionStatus.HTML_WRAPPER: "html_wrapper",
}


def load_actionable_documents(queue_path: Path | None = None) -> list[dict[str, Any]]:
    path = queue_path or QUEUE_B39
    if not path.is_file():
        raise FileNotFoundError(f"fila institucional ausente: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    docs = list(data.get("actionable_documents") or [])
    if not docs:
        raise ValueError("actionable_documents vazio na fila B.39")
    return docs


def ocr_runtime_probe(pdf_validation: dict[str, Any] | None = None) -> dict[str, Any]:
    return merged_ocr_probe_for_recovery(pdf_validation)


def _classify_failure(row: dict[str, Any]) -> str:
    disp = str(row.get("current_disposition") or row.get("failure_category") or "")
    integrity = str(row.get("integrity_status") or "")
    extraction = str(row.get("extraction_status") or "")
    if disp == "already_valid":
        return "document_already_recovered"
    if disp == "recoverable_ocr" or row.get("ocr_required") is True:
        return "ocr_necessary"
    if disp == "recoverable_parsing":
        return "native_parsing_recoverable"
    if integrity == "pdf_corrupt":
        return "pdf_corrupted"
    if not row.get("local_bytes_available"):
        return "pdf_unavailable"
    if extraction == "failed":
        return "extraction_failure"
    if disp:
        return disp
    return "cause_unknown"


def _native_parsing_possible(row: dict[str, Any], failure: str) -> bool | None:
    if failure == "native_parsing_recoverable":
        return True
    if failure in {"ocr_necessary", "pdf_corrupted", "pdf_unavailable"}:
        return False
    if failure == "document_already_recovered":
        return True
    return None


def _ocr_required_field(row: dict[str, Any], failure: str) -> bool | None:
    """Apenas diagnóstico histórico — execução usa páginas pós-extração nativa."""
    if failure == "ocr_necessary":
        return True
    if failure == "native_parsing_recoverable":
        return False
    ext = str(row.get("extraction_status") or "").lower()
    if ext in {"ocr_pending", "ocr_required"}:
        return True
    if row.get("ocr_required") is True:
        return True
    if row.get("ocr_required") is False:
        return False
    return None


def _cvm_identifier_fields(row: dict[str, Any], meta: dict[str, Any] | None) -> dict[str, Any]:
    meta = meta or {}
    document_code = meta.get("cvm_code") or meta.get("document_code") or meta.get("doc_type")
    num_protocolo = row.get("num_protocolo") or meta.get("num_protocolo")
    protocol_full = row.get("protocol") or meta.get("protocol")
    if not num_protocolo and protocol_full:
        digits = "".join(ch for ch in str(protocol_full) if ch.isdigit())
        if len(digits) >= 6:
            num_protocolo = digits[:9]
    return {
        "document_code": document_code,
        "num_protocolo": num_protocolo,
        "protocol_full": protocol_full,
    }


def _pages_need_adaptive_ocr(result) -> bool:
    if not result.pages:
        return result.status == PdfExtractionStatus.OCR_PENDING
    return any(p.status == PdfPageStatus.SCANNED_LIKELY for p in result.pages)


def _attempt_recovery(
    row: dict[str, Any],
    *,
    campaign_id: str,
    resolved: ResolvedInstitutionalPdf,
    ocr_functional: bool,
) -> dict[str, Any]:
    failure = _classify_failure(row)
    if failure == "document_already_recovered":
        return {
            "recovery_attempted": False,
            "recovery_result": "already_valid",
            "recovery_method": None,
        }
    pdf_path = resolved.path
    if not pdf_path:
        return {
            "recovery_attempted": False,
            "recovery_result": "pdf_not_resolved",
            "recovery_method": resolved.resolution_method,
        }
    expected_sha = str(row.get("raw_sha256") or "").strip() or None
    byte_check = verify_expected_byte_sha(pdf_path, expected_sha)
    if byte_check.get("required") and not byte_check.get("verified"):
        return {
            "recovery_attempted": False,
            "recovery_result": "byte_hash_mismatch",
            "recovery_method": resolved.resolution_method,
            "byte_identity_verified": False,
            "local_byte_sha256": byte_check.get("observed_sha256"),
        }
    payload = pdf_path.read_bytes()
    native_result = extract_pdf_text(payload, enable_ocr=False)
    native_status = native_result.status
    needs_ocr = _pages_need_adaptive_ocr(native_result)
    adaptive_applied = False
    ocr_deferred = False
    if needs_ocr and ocr_functional:
        result = extract_pdf_text(payload, enable_ocr=True)
        adaptive_applied = True
    elif needs_ocr and not ocr_functional:
        if native_status in {PdfExtractionStatus.COMPLETE, PdfExtractionStatus.PARTIAL}:
            result = native_result
            ocr_deferred = True
        else:
            return {
                "recovery_attempted": False,
                "recovery_result": "blocked_missing_ocr_runtime",
                "recovery_method": "extract_pdf_text",
                "native_extraction_status": native_status.value,
                "adaptive_ocr_required": True,
                "byte_identity_verified": True if byte_check.get("verified") else None,
                "local_byte_sha256": byte_check.get("observed_sha256"),
            }
    else:
        result = native_result
    recovery_result = _EXTRACTION_TO_RESULT.get(result.status, "extraction_unknown")
    return {
        "recovery_attempted": True,
        "recovery_result": recovery_result,
        "recovery_method": "modules.scrapers.core.pdf.extract_pdf_text",
        "extraction_status_observed": result.status.value,
        "native_extraction_status": native_status.value,
        "adaptive_ocr_applied": adaptive_applied,
        "adaptive_ocr_required": needs_ocr,
        "ocr_deferred_missing_runtime": ocr_deferred,
        "extracted_char_count": len(result.documental_text),
        "ocr_pages_used": list(result.ocr_pages),
        "scanned_like_pages": sum(
            1 for p in result.pages if p.status == PdfPageStatus.SCANNED_LIKELY
        ),
        "byte_identity_verified": True if byte_check.get("verified") else byte_check.get("required") is False,
        "local_byte_sha256": byte_check.get("observed_sha256"),
        "text_sha256_observed": result.text_sha256,
    }


def build_recovery_diagnostics(
    *,
    queue_path: Path | None = None,
    campaign_id: str = "sabesp_expansao_2026",
    ocr_probe: dict[str, Any] | None = None,
    pdf_runtime_validation: dict[str, Any] | None = None,
    attempt_recovery: bool = True,
    wave: str = "B45",
) -> dict[str, Any]:
    probe = ocr_probe or ocr_runtime_probe(pdf_runtime_validation)
    ocr_functional = bool(probe.get("ocr_runtime_functional"))
    actionable = load_actionable_documents(queue_path)
    diagnostics: list[dict[str, Any]] = []
    ocr_only = 0
    resolved_count = 0
    for row in actionable:
        failure = _classify_failure(row)
        ocr_req = _ocr_required_field(row, failure)
        resolved = resolve_local_pdf_path(row, campaign_id)
        if resolved.current_bytes_available:
            resolved_count += 1
        byte_check = (
            verify_expected_byte_sha(resolved.path, str(row.get("raw_sha256") or "").strip() or None)
            if resolved.path
            else {"required": bool(row.get("raw_sha256")), "verified": False, "observed_sha256": None}
        )
        ident = _cvm_identifier_fields(row, resolved.meta)
        entry: dict[str, Any] = {
            "record_id": row.get("record_id"),
            "stable_id": row.get("stable_id"),
            "document_code": ident.get("document_code"),
            "num_protocolo": ident.get("num_protocolo"),
            "protocol": ident.get("protocol_full") or row.get("protocol"),
            "sequence": row.get("num_sequencia"),
            "version": row.get("num_versao"),
            "source_url": row.get("url"),
            "original_run_id": row.get("original_run_id"),
            "expected_byte_sha256": row.get("raw_sha256"),
            "historical_local_bytes_available": resolved.historical_bytes_available,
            "current_local_bytes_available": resolved.current_bytes_available,
            "local_bytes_available": resolved.current_bytes_available,
            "local_byte_sha256": byte_check.get("observed_sha256"),
            "byte_hash_verified": byte_check.get("verified"),
            "pdf_resolution_method": resolved.resolution_method,
            "sidecar_reference": resolved.sidecar_path,
            "page_count": row.get("page_count"),
            "affected_pages": row.get("scanned_pages"),
            "queue_extraction_status": row.get("extraction_status"),
            "integrity_status": row.get("integrity_status"),
            "failure_category": failure,
            "native_parsing_possible": _native_parsing_possible(row, failure),
            "ocr_required": ocr_req,
            "remaining_action": row.get("failure_reason") or row.get("proposed_recovery"),
            "evidence_reference": row.get("_evidence_key") or "institutional_document_recovery_queue_b39",
        }
        if attempt_recovery:
            attempt = _attempt_recovery(
                row, campaign_id=campaign_id, resolved=resolved, ocr_functional=ocr_functional
            )
            entry.update(attempt)
            entry["recovery_method"] = attempt.get("recovery_method")
            if attempt.get("adaptive_ocr_required"):
                ocr_only += 1
        else:
            entry["recovery_attempted"] = False
            entry["recovery_result"] = "diagnostics_only"
            if ocr_req is True:
                ocr_only += 1
        record_id = str(row.get("record_id"))
        if record_id == PROTOCOL_984465_RECORD:
            entry["protocol_984465"] = True
            entry["byte_identity_verified"] = bool(byte_check.get("verified"))
        if record_id == PRIORITY_QUARANTINE_RECORD:
            entry["priority_quarantine_01444327122023010452871297"] = True
        diagnostics.append(entry)
    synthetic = [
        d
        for d in diagnostics
        if str(d.get("record_id", "")).startswith(SYNTHETIC_RECORD_PREFIXES)
        or d.get("failure_category") in SYNTHETIC_FAILURE_CATEGORIES
    ]
    if synthetic:
        raise ValueError(f"registros sintéticos na fila: {len(synthetic)}")
    return {
        "schema_version": "institutional_recovery_diagnostics_v3",
        "wave": wave,
        "queue_source": (queue_path or QUEUE_B39).name,
        "diagnostics_count": len(diagnostics),
        "queue_actionable_count": len(actionable),
        "pdf_resolved_current_bytes_count": resolved_count,
        "ocr_only_count": ocr_only,
        "synthetic_records_count": 0,
        "ocr_runtime_probe": probe,
        "ocr_runtime_functional": ocr_functional,
        "documents": diagnostics,
    }


def build_recovery_execution(
    diagnostics_payload: dict[str, Any],
    *,
    wave: str = "B45",
) -> dict[str, Any]:
    docs = diagnostics_payload.get("documents") or []
    recovered_complete = sum(
        1 for d in docs if str(d.get("recovery_result") or "") == "native_text_complete"
    )
    recovered_partial = sum(
        1 for d in docs if str(d.get("recovery_result") or "") == "native_text_partial"
    )
    reintegrated_complete = sum(
        1
        for d in docs
        if d.get("adaptive_ocr_applied")
        and str(d.get("recovery_result") or "") == "native_text_complete"
        and str(d.get("native_extraction_status") or "") != "complete"
    )
    recovered_native = recovered_complete + recovered_partial
    p984 = next((d for d in docs if d.get("protocol_984465")), None)
    if p984:
        rr = str(p984.get("recovery_result") or "")
        if rr == "native_text_complete":
            status_984 = "native_complete"
        elif rr == "native_text_partial":
            status_984 = "native_partial_improved"
        elif p984.get("byte_identity_verified"):
            status_984 = "identity_verified_extraction_partial"
        elif rr == "blocked_missing_ocr_runtime":
            status_984 = "identity_verified_ocr_blocked"
        else:
            status_984 = "pending_directed_recovery"
    else:
        status_984 = "record_not_in_actionable_queue"
    unknown = sum(1 for d in docs if d.get("failure_category") == "cause_unknown")
    return {
        "schema_version": "institutional_recovery_execution_v5",
        "wave": wave,
        "diagnostics_count": diagnostics_payload.get("diagnostics_count"),
        "queue_count": diagnostics_payload.get("queue_actionable_count"),
        "pdf_resolved_current_bytes_count": diagnostics_payload.get("pdf_resolved_current_bytes_count"),
        "ocr_only_count": diagnostics_payload.get("ocr_only_count"),
        "ocr_runtime_functional": diagnostics_payload.get("ocr_runtime_functional"),
        "documents_recovered_this_wave": recovered_native,
        "documents_complete_extraction": recovered_complete,
        "documents_partial_extraction": recovered_partial,
        "documents_reintegrated_complete_via_ocr": reintegrated_complete,
        "recovered_without_ocr": sum(
            1
            for d in docs
            if str(d.get("recovery_result") or "") == "native_text_complete"
            and not d.get("adaptive_ocr_applied")
        ),
        "protocol_984465_status": status_984,
        "priority_quarantine_01444327122023010452871297_status": next(
            (
                str(d.get("recovery_result"))
                for d in docs
                if d.get("priority_quarantine_01444327122023010452871297")
            ),
            "not_in_queue",
        ),
        "unknown_cause_count": unknown,
        "synthetic_eliminated": True,
    }


def recovery_payload_for_acceptance(
    diagnostics: dict[str, Any], execution: dict[str, Any]
) -> dict[str, Any]:
    return {**execution, "diagnostics": diagnostics, "documents": diagnostics.get("documents") or []}