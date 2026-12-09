"""Diagnóstico OCR offline — B.34."""

from __future__ import annotations

from modules.scrapers.core.pdf import diagnose_ocr_runtime, extract_pdf_text


def test_diagnose_ocr_runtime_structure() -> None:
    diag = diagnose_ocr_runtime(requested=False)
    assert "tesseract_path" in diag
    assert "poppler_path" in diag
    assert "blocker" in diag
    assert diag["requested"] is False


def test_extract_pdf_text_empty_payload_safe() -> None:
    result = extract_pdf_text(b"", enable_ocr=False)
    assert result.documental_text == ""


def test_ocr_fixture_minimal_pdf_without_network() -> None:
    minimal = (
        b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF"
    )
    result = extract_pdf_text(minimal, enable_ocr=False)
    assert result.page_count >= 0