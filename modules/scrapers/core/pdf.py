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


@dataclass
class PdfExtractResult:
    text: str
    page_count: int
    status: PdfExtractionStatus
    raw_sha256: str
    text_sha256: str
    content_type: str
    pages: list[PdfPageRecord] = field(default_factory=list)
    ocr_pages: tuple[int, ...] = ()
    error_detail: str = ""

    @property
    def empty_pages(self) -> int:
        return sum(1 for p in self.pages if p.status == PdfPageStatus.EMPTY)

    def to_meta(self) -> dict[str, object]:
        return {
            "extraction_status": self.status.value,
            "page_count": self.page_count,
            "empty_pages": self.empty_pages,
            "raw_sha256": self.raw_sha256,
            "text_sha256": self.text_sha256,
            "content_type": self.content_type,
            "ocr_pages": list(self.ocr_pages),
            "text_len": len(self.text),
            "error_detail": self.error_detail[:240],
            "pages": [
                {
                    "index": p.index,
                    "status": p.status.value,
                    "text_sha256": p.text_sha256,
                    "char_count": p.char_count,
                }
                for p in self.pages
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


def extract_pdf_text(payload: bytes) -> PdfExtractResult:
    raw_sha = hashlib.sha256(payload).hexdigest()
    if _looks_like_html(payload) and not is_pdf_bytes(payload):
        return PdfExtractResult(
            text="",
            page_count=0,
            status=PdfExtractionStatus.HTML_WRAPPER,
            raw_sha256=raw_sha,
            text_sha256=hashlib.sha256(b"").hexdigest(),
            content_type="text/html",
        )
    if not is_pdf_bytes(payload):
        return PdfExtractResult(
            text="",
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
            text="",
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
                text="",
                page_count=len(reader.pages),
                status=PdfExtractionStatus.ENCRYPTED,
                raw_sha256=raw_sha,
                text_sha256=hashlib.sha256(b"").hexdigest(),
                content_type="application/pdf",
            )
    page_count = len(reader.pages)
    ordered_parts: list[str] = []
    page_records: list[PdfPageRecord] = []
    for idx, page in enumerate(reader.pages, start=1):
        try:
            chunk = (page.extract_text() or "").strip()
        except Exception:
            chunk = ""
            page_records.append(
                PdfPageRecord(
                    index=idx,
                    status=PdfPageStatus.EXTRACT_ERROR,
                    text_sha256="",
                    char_count=0,
                )
            )
            ordered_parts.append(f"[página {idx}: erro de extração]")
            continue
        if not chunk:
            page_records.append(
                PdfPageRecord(
                    index=idx,
                    status=PdfPageStatus.EMPTY,
                    text_sha256="",
                    char_count=0,
                )
            )
            ordered_parts.append(f"[página {idx}: sem texto extraível]")
            continue
        page_records.append(
            PdfPageRecord(
                index=idx,
                status=PdfPageStatus.TEXT,
                text_sha256=hashlib.sha256(chunk.encode("utf-8")).hexdigest(),
                char_count=len(chunk),
            )
        )
        ordered_parts.append(chunk)
    text = _normalize_pdf_text("\n\n".join(ordered_parts))
    empty = sum(1 for p in page_records if p.status == PdfPageStatus.EMPTY)
    errors = sum(1 for p in page_records if p.status == PdfPageStatus.EXTRACT_ERROR)
    if page_count == 0:
        status = PdfExtractionStatus.CORRUPT
    elif errors > 0 or empty > 0:
        status = PdfExtractionStatus.PARTIAL
    else:
        status = PdfExtractionStatus.COMPLETE
    return PdfExtractResult(
        text=text,
        page_count=page_count,
        status=status,
        raw_sha256=raw_sha,
        text_sha256=hashlib.sha256(text.encode("utf-8")).hexdigest(),
        content_type="application/pdf",
        pages=page_records,
    )


def fetch_and_extract_pdf(url: str, *, timeout: float) -> tuple[PdfExtractResult, bytes]:
    payload, content_type = fetch_binary(url, timeout=timeout)
    result = extract_pdf_text(payload)
    if result.status not in {PdfExtractionStatus.NON_PDF, PdfExtractionStatus.HTML_WRAPPER}:
        result = PdfExtractResult(
            text=result.text,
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