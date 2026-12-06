"""PDF — texto documental sem marcadores artificiais."""

import io

from pypdf import PdfWriter

from modules.scrapers.core.pdf import PdfExtractionStatus, extract_pdf_text, is_pdf_bytes


def _blank_pdf() -> bytes:
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    buffer = io.BytesIO()
    writer.write(buffer)
    payload = buffer.getvalue()
    assert is_pdf_bytes(payload)
    return payload


def test_documental_text_has_no_placeholder_markers() -> None:
    result = extract_pdf_text(_blank_pdf())
    assert "[página" not in result.documental_text
    assert result.status in {
        PdfExtractionStatus.OCR_PENDING,
        PdfExtractionStatus.PARTIAL,
    }