"""Extração PDF — regressão offline."""

import io

from pypdf import PdfWriter

from modules.scrapers.core.pdf import extract_pdf_text, is_pdf_bytes


def _tiny_pdf(text: str) -> bytes:
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    buffer = io.BytesIO()
    writer.write(buffer)
    payload = buffer.getvalue()
    assert is_pdf_bytes(payload)
    return payload


def test_extract_pdf_detects_non_pdf():
    result = extract_pdf_text(b"not a pdf")
    assert result.page_count == 0
    assert result.text == ""
    assert result.content_type == "non-pdf"


def test_extract_pdf_empty_page_counts():
    payload = _tiny_pdf("")
    result = extract_pdf_text(payload)
    assert result.page_count == 1
    assert result.empty_pages >= 1
    assert result.raw_sha256
    assert result.text_sha256