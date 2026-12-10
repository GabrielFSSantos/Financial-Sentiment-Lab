"""Resolução adversarial de PDF institucional — B.45."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from modules.datasets.institutional_pdf_resolution import (
    resolve_local_pdf_path,
    verify_expected_byte_sha,
)
from modules.datasets.institutional_recovery_b44 import (
    PROTOCOL_984465_BYTE_SHA,
    PROTOCOL_984465_RECORD,
    build_recovery_diagnostics,
)
from modules.scrapers import PROJECT_ROOT
from modules.scrapers.core.pdf import PdfExtractionStatus, extract_pdf_text


def test_resolve_984465_via_sidecar_not_glob():
    row = {
        "source": "cvm_ipe",
        "record_id": PROTOCOL_984465_RECORD,
        "original_run_id": "wave_cand_full_recollection_b11_cvm_ipe_2022q2_20261207",
        "stable_id": "ipe_01444324052022020447050828_2",
        "raw_sha256": PROTOCOL_984465_BYTE_SHA,
        "local_bytes_available": False,
        "quarantine_recoverable_evidence_path": (
            "outputs/campaigns/sabesp_expansao_2026/scrape/meta/runs/"
            "wave_cand_full_recollection_b11_cvm_ipe_2022q2_20261207/cvm_ipe_document_meta.jsonl"
        ),
    }
    resolved = resolve_local_pdf_path(row, "sabesp_expansao_2026")
    assert resolved.current_bytes_available
    assert resolved.resolution_method in {
        "sidecar_pdf_path",
        "sidecar_document_path",
        "cache_stable_id_sha",
        "cache_stable_id_sha_verified",
        "cache_sha256_indexed",
    }
    assert "raw/*.pdf" not in resolved.resolution_method


def test_verify_byte_hash_mismatch(tmp_path: Path):
    pdf = tmp_path / "x.pdf"
    pdf.write_bytes(b"%PDF-1.4 fake")
    observed = verify_expected_byte_sha(pdf, "0" * 64)
    assert observed["required"] is True
    assert observed["verified"] is False


def test_recovery_partial_not_complete_by_char_threshold():
    diag = build_recovery_diagnostics(wave="B45", attempt_recovery=True)
    docs = diag.get("documents") or []
    p984 = next(d for d in docs if d.get("protocol_984465"))
    assert p984.get("current_local_bytes_available") is True
    if p984.get("recovery_attempted"):
        assert p984.get("recovery_result") != "native_text_complete" or (
            p984.get("extraction_status_observed") == PdfExtractionStatus.COMPLETE.value
        )


def test_reportlab_native_extraction_fixture():
    try:
        import io
        from reportlab.pdfgen import canvas
    except ImportError:
        pytest.skip("reportlab ausente")
    buffer = io.BytesIO()
    c = canvas.Canvas(buffer, pagesize=(200, 200))
    c.drawString(10, 180, "texto nativo teste")
    c.save()
    result = extract_pdf_text(buffer.getvalue(), enable_ocr=False)
    assert result.status in {PdfExtractionStatus.COMPLETE, PdfExtractionStatus.PARTIAL}
    assert len(result.documental_text) > 10


def test_queue_actionable_count_33():
    queue = json.loads(
        (
            PROJECT_ROOT / "docs/research_trail/institutional_document_recovery_queue_b39_20261210.json"
        ).read_text(encoding="utf-8")
    )
    assert len(queue.get("actionable_documents") or []) == 33