"""Recuperação direcionada CVM — contrato offline (cache local e fixtures sintéticas)."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

from modules.scrapers import PROJECT_ROOT
from modules.scrapers.core.pdf import PdfExtractionStatus, extract_pdf_text
from modules.scrapers.scripts.run_cvm_directed_protocol_recovery import _directed_eligible


def test_directed_eligible_rejects_partial_and_scanned() -> None:
    cache_pdf = (
        PROJECT_ROOT
        / "outputs/campaigns/sabesp_expansao_2026/cache/cvm_ipe/pdfs/"
        "ipe_01444324052022020447050828_2/fd9c08d1e026.pdf"
    )
    if not cache_pdf.is_file():
        pytest.skip("cache 984465 ausente")
    extracted = extract_pdf_text(cache_pdf.read_bytes(), enable_ocr=False)
    assert extracted.status == PdfExtractionStatus.PARTIAL
    eligible, elig_reason = _directed_eligible(extracted, min_chars=200, ocr_blocker="tesseract_not_in_path")
    assert not eligible
    assert "partial" in elig_reason or "scanned" in elig_reason


def test_directed_recovery_984465_from_cache_without_network() -> None:
    cache_pdf = (
        PROJECT_ROOT
        / "outputs/campaigns/sabesp_expansao_2026/cache/cvm_ipe/pdfs/"
        "ipe_01444324052022020447050828_2/fd9c08d1e026.pdf"
    )
    if not cache_pdf.is_file():
        pytest.skip("cache 984465 ausente")
    out = PROJECT_ROOT / "outputs/_pytest_cvm/directed_984465_test_b19.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        sys.executable,
        "-m",
        "modules.scrapers.scripts.run_cvm_directed_protocol_recovery",
        "--skip-network",
        "--use-cache-bytes",
        str(cache_pdf),
        "--enable-ocr",
        "--json-out",
        str(out),
    ]
    proc = subprocess.run(cmd, cwd=PROJECT_ROOT, capture_output=True, text=True, timeout=120)
    assert proc.returncode == 1, proc.stderr or proc.stdout
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["directed_eligible"] is False
    assert payload["extraction_status"] == "partial"
    assert payload.get("ocr_applied") is False


def test_upsert_document_meta_idempotent_by_record_id(tmp_path: Path) -> None:
    from modules.scrapers.schema.document_meta import _read_sidecar_rows, upsert_document_meta

    path = tmp_path / "cvm_ipe_document_meta.jsonl"
    upsert_document_meta(path, "cvm_ipe_5c5159c52c5a", {"directed_recovery": True, "directed_wave": "B18"})
    upsert_document_meta(
        path,
        "cvm_ipe_5c5159c52c5a",
        {
            "directed_recovery": True,
            "directed_recovery_disposition": "recovery_incomplete",
            "directed_recovery_errata_wave": "B19",
        },
    )
    rows = _read_sidecar_rows(path)
    assert len(rows) == 1
    assert rows[0]["directed_recovery_disposition"] == "recovery_incomplete"


def _minimal_text_pdf(body: bytes) -> bytes:
    from tests.test_pdf_extract import _single_page_text_pdf

    return _single_page_text_pdf(body.decode("utf-8"))