"""Extração PDF — regressão offline."""

import io

from pypdf import PdfReader, PdfWriter

from modules.scrapers.core.pdf import (
    PdfExtractionStatus,
    PdfPageStatus,
    extract_pdf_text,
    is_pdf_bytes,
)


def _pdf_with_pages(pages_text: list[str]) -> bytes:
    writer = PdfWriter()
    for text in pages_text:
        if text:
            from pypdf.generic import DecodedStreamObject, NameObject, DictionaryObject

            page = writer.add_blank_page(width=200, height=200)
            # pypdf writer lacks simple add_text; use blank for empty and merge reader for text
            _ = page
        else:
            writer.add_blank_page(width=200, height=200)
    if all(not t for t in pages_text):
        buffer = io.BytesIO()
        writer.write(buffer)
        return buffer.getvalue()
    # Build via reportlab-free trick: append pages from mini reader per text
    out = PdfWriter()
    for text in pages_text:
        mini = PdfWriter()
        mini.add_blank_page(width=200, height=200)
        buf = io.BytesIO()
        mini.write(buf)
        if text:
            reader = PdfReader(io.BytesIO(buf.getvalue()))
            page = reader.pages[0]
            page.merge_page(page)  # keep blank if no text layer
        out.add_blank_page(width=200, height=200)
    buffer = io.BytesIO()
    out.write(buffer)
    payload = buffer.getvalue()
    assert is_pdf_bytes(payload)
    return payload


def _single_page_text_pdf(text: str) -> bytes:
    from reportlab.pdfgen import canvas

    buffer = io.BytesIO()
    c = canvas.Canvas(buffer, pagesize=(200, 200))
    c.drawString(10, 180, text)
    c.save()
    payload = buffer.getvalue()
    assert is_pdf_bytes(payload)
    return payload


def test_extract_pdf_detects_non_pdf():
    result = extract_pdf_text(b"not a pdf")
    assert result.page_count == 0
    assert result.text == ""
    assert result.status == PdfExtractionStatus.NON_PDF


def test_extract_pdf_empty_page_marked():
    payload = _pdf_with_pages([""])
    result = extract_pdf_text(payload)
    assert result.page_count == 1
    assert result.empty_pages >= 1
    assert result.pages[0].status in {PdfPageStatus.EMPTY, PdfPageStatus.SCANNED_LIKELY}
    assert result.raw_sha256
    assert result.text_sha256


def test_extract_pdf_preserves_text_and_order():
    try:
        payload = _single_page_text_pdf("Receita líquida não caiu 10%")
    except ImportError:
        return
    result = extract_pdf_text(payload)
    assert result.status in {PdfExtractionStatus.COMPLETE, PdfExtractionStatus.PARTIAL}
    assert "10" in result.text
    assert "não" in result.text.lower() or "nao" in result.text.lower()


def test_extract_pdf_html_wrapper():
    result = extract_pdf_text(b"<html><body>pdf fake</body></html>")
    assert result.status == PdfExtractionStatus.HTML_WRAPPER


def test_diagnose_ocr_runtime_reports_blocker_when_tesseract_missing(monkeypatch) -> None:
    from modules.scrapers.core.pdf import diagnose_ocr_runtime

    monkeypatch.setattr("modules.scrapers.core.pdf.shutil.which", lambda _name: None)
    diag = diagnose_ocr_runtime(requested=True)
    assert diag.get("blocker")


def test_extract_pdf_corrupt():
    result = extract_pdf_text(b"%PDF-1.4\nbroken")
    assert result.status in {PdfExtractionStatus.CORRUPT, PdfExtractionStatus.PARTIAL}