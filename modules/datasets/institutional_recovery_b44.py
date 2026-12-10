"""Recuperação institucional B.44 — fila real B.39, sem preenchimento sintético."""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from modules.scrapers import PROJECT_ROOT

PROTOCOL_984465_RECORD = "cvm_ipe_5c5159c52c5a"
PROTOCOL_984465_BYTE_SHA = "fd9c08d1e026d750a06d4c8e8cc6680c695f641dc2f1832920f91cc6a0c20172"
QUEUE_B39 = PROJECT_ROOT / "docs/research_trail/institutional_document_recovery_queue_b39_20261210.json"

SYNTHETIC_RECORD_PREFIXES = ("pending_fill_",)
SYNTHETIC_FAILURE_CATEGORIES = frozenset({"inventory_queue_reference"})


def _sha256_file(path: Path) -> str | None:
    if not path.is_file():
        return None
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_actionable_documents(queue_path: Path | None = None) -> list[dict[str, Any]]:
    path = queue_path or QUEUE_B39
    if not path.is_file():
        raise FileNotFoundError(f"fila institucional ausente: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    docs = list(data.get("actionable_documents") or [])
    if not docs:
        raise ValueError("actionable_documents vazio na fila B.39")
    return docs


def ocr_runtime_probe() -> dict[str, Any]:
    """Sonda OCR/PDF — não basta `tesseract --version`."""
    bins = {
        "tesseract": shutil.which("tesseract"),
        "pdftoppm": shutil.which("pdftoppm"),
        "pdftotext": shutil.which("pdftotext"),
        "pdfinfo": shutil.which("pdfinfo"),
    }
    present = {k: v is not None for k, v in bins.items()}
    languages: list[str] = []
    version_ok = False
    functional_ocr = False
    if bins["tesseract"]:
        try:
            out = subprocess.run(
                ["tesseract", "--version"],
                check=True,
                capture_output=True,
                text=True,
                timeout=15,
            )
            version_ok = "tesseract" in (out.stdout or "").lower()
            lang_out = subprocess.run(
                ["tesseract", "--list-langs"],
                capture_output=True,
                text=True,
                timeout=15,
            )
            for line in (lang_out.stdout or "").splitlines():
                code = line.strip()
                if code and not code.startswith("List of"):
                    languages.append(code)
        except (subprocess.SubprocessError, OSError):
            version_ok = False
    if all(present.values()) and version_ok and "por" in languages:
        try:
            with tempfile.TemporaryDirectory() as tmp:
                tdir = Path(tmp)
                # PDF mínimo com texto (hex stream)
                mini = tdir / "probe.pdf"
                mini.write_bytes(
                    b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n"
                    b"2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
                    b"3 0 obj<</Type/Page/MediaBox[0 0 200 200]/Parent 2 0 R/Contents 4 0 R>>endobj\n"
                    b"4 0 obj<</Length 44>>stream\nBT /F1 12 Tf 50 150 Td (teste) Tj ET\nendstream\n"
                    b"endobj\nxref\n0 5\ntrailer<</Size 5/Root 1 0 R>>\nstartxref\n0\n%%EOF\n"
                )
                prefix = tdir / "page"
                subprocess.run(
                    ["pdftoppm", "-png", "-f", "1", "-l", "1", str(mini), str(prefix)],
                    check=True,
                    capture_output=True,
                    timeout=30,
                )
                png = next(tdir.glob("page*.png"), None)
                if png and png.is_file():
                    subprocess.run(
                        ["tesseract", str(png), str(tdir / "out"), "-l", "por"],
                        check=True,
                        capture_output=True,
                        timeout=30,
                    )
                    ocr_text = (tdir / "out.txt").read_text(encoding="utf-8", errors="replace")
                    functional_ocr = "teste" in ocr_text.lower()
        except (subprocess.SubprocessError, OSError, StopIteration):
            functional_ocr = False
    return {
        "binaries_present": present,
        "tesseract_version_ok": version_ok,
        "languages": languages,
        "functional_ocr": functional_ocr,
        "ocr_runtime_functional": functional_ocr,
    }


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
    if row.get("ocr_required") is True:
        return True
    if row.get("ocr_required") is False:
        return False
    if failure == "ocr_necessary":
        return True
    if failure == "native_parsing_recoverable":
        return False
    return None


def _resolve_local_pdf_path(row: dict[str, Any], campaign_id: str) -> Path | None:
    run_id = str(row.get("original_run_id") or row.get("run_id") or "").strip()
    record_id = str(row.get("record_id") or "").strip()
    if not run_id or not record_id:
        return None
    base = PROJECT_ROOT / "outputs/campaigns" / campaign_id / "runs" / run_id
    for pattern in (f"**/{record_id}*.pdf", f"**/*{record_id}*", "**/raw/*.pdf"):
        matches = sorted(base.glob(pattern))
        if matches:
            return matches[0]
    sidecar = base / "sidecars" / f"{record_id}.json"
    if sidecar.is_file():
        try:
            meta = json.loads(sidecar.read_text(encoding="utf-8"))
            rel = str(meta.get("pdf_path") or meta.get("local_pdf") or "").strip()
            if rel:
                candidate = base / rel
                if candidate.is_file():
                    return candidate
        except json.JSONDecodeError:
            pass
    return None


def _attempt_native_recovery(row: dict[str, Any], *, campaign_id: str) -> dict[str, Any]:
    failure = _classify_failure(row)
    if failure != "native_parsing_recoverable":
        return {
            "recovery_attempted": False,
            "recovery_result": "not_applicable",
            "recovery_method": None,
        }
    pdf_path = _resolve_local_pdf_path(row, campaign_id)
    if not pdf_path or not shutil.which("pdftotext"):
        return {
            "recovery_attempted": bool(pdf_path),
            "recovery_result": "blocked_missing_runtime",
            "recovery_method": "pdftotext",
        }
    try:
        out = subprocess.run(
            ["pdftotext", "-layout", str(pdf_path), "-"],
            check=True,
            capture_output=True,
            text=True,
            timeout=120,
        )
        text = (out.stdout or "").strip()
        if len(text) >= 80:
            return {
                "recovery_attempted": True,
                "recovery_result": "native_text_extracted",
                "recovery_method": "pdftotext",
                "extracted_char_count": len(text),
            }
        return {
            "recovery_attempted": True,
            "recovery_result": "native_text_insufficient",
            "recovery_method": "pdftotext",
            "extracted_char_count": len(text),
        }
    except (subprocess.SubprocessError, OSError) as exc:
        return {
            "recovery_attempted": True,
            "recovery_result": f"native_failed:{type(exc).__name__}",
            "recovery_method": "pdftotext",
        }


def build_recovery_diagnostics(
    *,
    queue_path: Path | None = None,
    campaign_id: str = "sabesp_expansao_2026",
    ocr_probe: dict[str, Any] | None = None,
    attempt_recovery: bool = True,
    wave: str = "B44",
) -> dict[str, Any]:
    probe = ocr_probe or ocr_runtime_probe()
    actionable = load_actionable_documents(queue_path)
    diagnostics: list[dict[str, Any]] = []
    ocr_only = 0
    for row in actionable:
        failure = _classify_failure(row)
        ocr_req = _ocr_required_field(row, failure)
        if ocr_req is True:
            ocr_only += 1
        pdf_path = _resolve_local_pdf_path(row, campaign_id)
        local_bytes = row.get("local_bytes_available")
        local_sha = _sha256_file(pdf_path) if pdf_path else None
        entry: dict[str, Any] = {
            "record_id": row.get("record_id"),
            "stable_id": row.get("stable_id"),
            "protocol": row.get("protocol") or row.get("num_protocolo"),
            "sequence": row.get("num_sequencia"),
            "version": row.get("num_versao"),
            "source_url": row.get("url"),
            "original_run_id": row.get("original_run_id"),
            "expected_byte_sha256": row.get("raw_sha256"),
            "local_bytes_available": bool(local_bytes) if local_bytes is not None else bool(pdf_path),
            "local_byte_sha256": local_sha,
            "page_count": row.get("page_count"),
            "affected_pages": row.get("scanned_pages"),
            "extraction_status": row.get("extraction_status"),
            "integrity_status": row.get("integrity_status"),
            "failure_category": failure,
            "native_parsing_possible": _native_parsing_possible(row, failure),
            "ocr_required": ocr_req,
            "remaining_action": row.get("failure_reason") or row.get("proposed_recovery"),
            "evidence_reference": row.get("_evidence_key") or "institutional_document_recovery_queue_b39",
        }
        if attempt_recovery:
            attempt = _attempt_native_recovery(row, campaign_id=campaign_id)
            entry.update(attempt)
            entry["recovery_method"] = attempt.get("recovery_method")
        else:
            entry["recovery_attempted"] = False
            entry["recovery_result"] = "diagnostics_only"
        if str(row.get("record_id")) == PROTOCOL_984465_RECORD:
            entry["protocol_984465"] = True
            if local_sha and local_sha.lower() == PROTOCOL_984465_BYTE_SHA.lower():
                entry["byte_identity_verified"] = True
            else:
                entry["byte_identity_verified"] = False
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
        "schema_version": "institutional_recovery_diagnostics_v2",
        "wave": wave,
        "queue_source": (queue_path or QUEUE_B39).name,
        "diagnostics_count": len(diagnostics),
        "queue_actionable_count": len(actionable),
        "ocr_only_count": ocr_only,
        "synthetic_records_count": 0,
        "ocr_runtime_probe": probe,
        "ocr_runtime_functional": bool(probe.get("ocr_runtime_functional")),
        "documents": diagnostics,
    }


def build_recovery_execution(
    diagnostics_payload: dict[str, Any],
    *,
    wave: str = "B44",
) -> dict[str, Any]:
    docs = diagnostics_payload.get("documents") or []
    recovered = sum(
        1
        for d in docs
        if str(d.get("recovery_result") or "") in {"native_text_extracted", "recovered", "byte_verified"}
    )
    p984 = next((d for d in docs if d.get("protocol_984465")), None)
    if p984:
        if p984.get("recovery_result") == "native_text_extracted":
            status_984 = "native_partial_improved"
        elif p984.get("byte_identity_verified"):
            status_984 = "identity_verified_extraction_partial"
        else:
            status_984 = "pending_directed_recovery"
    else:
        status_984 = "record_not_in_actionable_queue"
    unknown = sum(1 for d in docs if d.get("failure_category") == "cause_unknown")
    return {
        "schema_version": "institutional_recovery_execution_v4",
        "wave": wave,
        "diagnostics_count": diagnostics_payload.get("diagnostics_count"),
        "queue_count": diagnostics_payload.get("queue_actionable_count"),
        "ocr_only_count": diagnostics_payload.get("ocr_only_count"),
        "ocr_runtime_functional": diagnostics_payload.get("ocr_runtime_functional"),
        "documents_recovered_this_wave": recovered,
        "recovered_without_ocr": recovered,
        "protocol_984465_status": status_984,
        "unknown_cause_count": unknown,
        "synthetic_eliminated": True,
    }


def recovery_payload_for_acceptance(
    diagnostics: dict[str, Any], execution: dict[str, Any]
) -> dict[str, Any]:
    return {**execution, "diagnostics": diagnostics, "documents": diagnostics.get("documents") or []}