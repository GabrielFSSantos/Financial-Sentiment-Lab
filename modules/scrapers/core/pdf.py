"""Download e extração de PDFs institucionais (CVM/RI)."""

from __future__ import annotations

import hashlib
import io
import re
from dataclasses import dataclass, field
from enum import Enum

from modules.scrapers.core.http import fetch_get

_PDF_MAGIC = b"%PDF"


class PdfPageStatus(str, Enum):
    TEXT = "text"
    EMPTY = "empty"
    SCANNED_LIKELY = "scanned_likely"
    EXTRACT_ERROR = "extract_error"


class PdfExtractionStatus(str, Enum):
    COMPLETE = "complete"
    PARTIAL = "partial"
    ENCRYPTED = "encrypted"
    CORRUPT = "corrupt"
    NON_PDF = "non_pdf"
    HTML_WRAPPER = "html_wrapper"
    OCR_PENDING = "ocr_pending"


@dataclass(frozen=True)
class PdfPageRecord:
    index: int
    status: PdfPageStatus
    text_sha256: str
    char_count: int
    note: str = ""


@dataclass
class PdfExtractResult:
    documental_text: str
    page_count: int
    status: PdfExtractionStatus
    raw_sha256: str
    text_sha256: str
    content_type: str
    pages: list[PdfPageRecord] = field(default_factory=list)
    ocr_pages: tuple[int, ...] = ()
    error_detail: str = ""

    @property
    def text(self) -> str:
        """Alias legado — preferir documental_text para o núcleo validado."""
        return self.documental_text

    @property
    def empty_pages(self) -> int:
        return sum(
            1
            for page in self.pages
            if page.status in {PdfPageStatus.EMPTY, PdfPageStatus.SCANNED_LIKELY}
        )

    def is_corpus_eligible(self, *, min_chars: int = 1) -> bool:
        return (
            self.status == PdfExtractionStatus.COMPLETE
            and len(self.documental_text.strip()) >= min_chars
        )

    def to_meta(self) -> dict[str, object]:
        return {
            "extraction_status": self.status.value,
            "page_count": self.page_count,
            "empty_pages": self.empty_pages,
            "raw_sha256": self.raw_sha256,
            "text_sha256": self.text_sha256,
            "content_type": self.content_type,
            "ocr_pages": list(self.ocr_pages),
            "documental_text_len": len(self.documental_text),
            "error_detail": self.error_detail[:240],
            "pages": [
                {
                    "index": page.index,
                    "status": page.status.value,
                    "text_sha256": page.text_sha256,
                    "char_count": page.char_count,
                    "note": page.note,
                }
                for page in self.pages
            ],
        }


def is_pdf_bytes(payload: bytes) -> bool:
    head = (payload or b"")[:1024].lstrip()
    return head.startswith(_PDF_MAGIC)


def _looks_like_html(payload: bytes) -> bool:
    head = (payload or b"")[:512].lower()
    return b"<html" in head or b"<!doctype html" in head


def fetch_binary(url: str, *, timeout: float) -> tuple[bytes, str]:
    response = fetch_get(url, timeout=timeout, headers={"Accept": "*/*"})
    content_type = str(response.headers.get("content-type", "") or "").split(";")[0].strip()
    return bytes(response.content), content_type


def _try_ocr_page(payload: bytes, page_index: int) -> str:
    try:
        import pytesseract
        from pdf2image import convert_from_bytes
    except ImportError:
        return ""
    try:
        images = convert_from_bytes(payload, first_page=page_index, last_page=page_index)
    except Exception:
        return ""
    if not images:
        return ""
    try:
        return (pytesseract.image_to_string(images[0], lang="por") or "").strip()
    except Exception:
        return ""


def extract_pdf_text(payload: bytes, *, enable_ocr: bool = False) -> PdfExtractResult:
    raw_sha = hashlib.sha256(payload).hexdigest()
    if _looks_like_html(payload) and not is_pdf_bytes(payload):
        return PdfExtractResult(
            documental_text="",
            page_count=0,
            status=PdfExtractionStatus.HTML_WRAPPER,
            raw_sha256=raw_sha,
            text_sha256=hashlib.sha256(b"").hexdigest(),
            content_type="text/html",
        )
    if not is_pdf_bytes(payload):
        return PdfExtractResult(
            documental_text="",
            page_count=0,
            status=PdfExtractionStatus.NON_PDF,
            raw_sha256=raw_sha,
            text_sha256=hashlib.sha256(b"").hexdigest(),
            content_type="non-pdf",
        )
    try:
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(payload))
    except Exception as exc:
        return PdfExtractResult(
            documental_text="",
            page_count=0,
            status=PdfExtractionStatus.CORRUPT,
            raw_sha256=raw_sha,
            text_sha256=hashlib.sha256(b"").hexdigest(),
            content_type="application/pdf",
            error_detail=str(exc),
        )
    if getattr(reader, "is_encrypted", False):
        try:
            reader.decrypt("")
        except Exception:
            return PdfExtractResult(
                documental_text="",
                page_count=len(reader.pages),
                status=PdfExtractionStatus.ENCRYPTED,
                raw_sha256=raw_sha,
                text_sha256=hashlib.sha256(b"").hexdigest(),
                content_type="application/pdf",
            )
    page_count = len(reader.pages)
    documental_parts: list[str] = []
    page_records: list[PdfPageRecord] = []
    ocr_used: list[int] = []
    for idx, page in enumerate(reader.pages, start=1):
        try:
            chunk = (page.extract_text() or "").strip()
        except Exception as exc:
            page_records.append(
                PdfPageRecord(
                    index=idx,
                    status=PdfPageStatus.EXTRACT_ERROR,
                    text_sha256="",
                    char_count=0,
                    note=str(exc)[:120],
                )
            )
            continue
        if not chunk and enable_ocr:
            chunk = _try_ocr_page(payload, idx)
            if chunk:
                ocr_used.append(idx)
        if not chunk:
            page_records.append(
                PdfPageRecord(
                    index=idx,
                    status=PdfPageStatus.SCANNED_LIKELY,
                    text_sha256="",
                    char_count=0,
                    note="sem camada de texto",
                )
            )
            continue
        page_records.append(
            PdfPageRecord(
                index=idx,
                status=PdfPageStatus.TEXT,
                text_sha256=hashlib.sha256(chunk.encode("utf-8")).hexdigest(),
                char_count=len(chunk),
            )
        )
        documental_parts.append(chunk)
    documental_text = _normalize_pdf_text("\n\n".join(documental_parts))
    errors = sum(1 for page in page_records if page.status == PdfPageStatus.EXTRACT_ERROR)
    empty_like = sum(
        1
        for page in page_records
        if page.status in {PdfPageStatus.EMPTY, PdfPageStatus.SCANNED_LIKELY}
    )
    text_pages = sum(1 for page in page_records if page.status == PdfPageStatus.TEXT)
    if page_count == 0:
        status = PdfExtractionStatus.CORRUPT
    elif errors > 0:
        status = PdfExtractionStatus.PARTIAL
    elif text_pages == 0 and empty_like > 0:
        status = PdfExtractionStatus.OCR_PENDING
    elif empty_like > 0:
        status = PdfExtractionStatus.PARTIAL
    else:
        status = PdfExtractionStatus.COMPLETE
    return PdfExtractResult(
        documental_text=documental_text,
        page_count=page_count,
        status=status,
        raw_sha256=raw_sha,
        text_sha256=hashlib.sha256(documental_text.encode("utf-8")).hexdigest(),
        content_type="application/pdf",
        pages=page_records,
        ocr_pages=tuple(ocr_used),
    )


def fetch_and_extract_pdf(
    url: str,
    *,
    timeout: float,
    enable_ocr: bool = False,
) -> tuple[PdfExtractResult, bytes]:
    payload, content_type = fetch_binary(url, timeout=timeout)
    result = extract_pdf_text(payload, enable_ocr=enable_ocr)
    if result.status not in {PdfExtractionStatus.NON_PDF, PdfExtractionStatus.HTML_WRAPPER}:
        result = PdfExtractResult(
            documental_text=result.documental_text,
            page_count=result.page_count,
            status=result.status,
            raw_sha256=result.raw_sha256,
            text_sha256=result.text_sha256,
            content_type=content_type or result.content_type,
            pages=result.pages,
            ocr_pages=result.ocr_pages,
            error_detail=result.error_detail,
        )
    return result, payload


def _normalize_pdf_text(text: str) -> str:
    collapsed = re.sub(r"[ \t]+\n", "\n", text)
    collapsed = re.sub(r"\n{3,}", "\n\n", collapsed)
    return collapsed.strip()