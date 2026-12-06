"""Download e extração de PDFs institucionais (CVM/RI)."""

from __future__ import annotations

import hashlib
import io
import re
from dataclasses import dataclass
from modules.scrapers.core.http import fetch_get

_PDF_MAGIC = b"%PDF"


@dataclass(frozen=True)
class PdfExtractResult:
    text: str
    page_count: int
    empty_pages: int
    raw_sha256: str
    text_sha256: str
    content_type: str
    ocr_pages: tuple[int, ...] = ()

    def to_meta(self) -> dict[str, object]:
        return {
            "page_count": self.page_count,
            "empty_pages": self.empty_pages,
            "raw_sha256": self.raw_sha256,
            "text_sha256": self.text_sha256,
            "content_type": self.content_type,
            "ocr_pages": list(self.ocr_pages),
            "text_len": len(self.text),
        }


def is_pdf_bytes(payload: bytes) -> bool:
    head = (payload or b"")[:1024].lstrip()
    return head.startswith(_PDF_MAGIC)


def fetch_binary(url: str, *, timeout: float) -> tuple[bytes, str]:
    response = fetch_get(url, timeout=timeout, headers={"Accept": "*/*"})
    content_type = str(response.headers.get("content-type", "") or "").split(";")[0].strip()
    return bytes(response.content), content_type


def extract_pdf_text(payload: bytes) -> PdfExtractResult:
    raw_sha = hashlib.sha256(payload).hexdigest()
    if not is_pdf_bytes(payload):
        text = ""
        return PdfExtractResult(
            text=text,
            page_count=0,
            empty_pages=0,
            raw_sha256=raw_sha,
            text_sha256=hashlib.sha256(text.encode()).hexdigest(),
            content_type="non-pdf",
        )
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(payload))
    page_count = len(reader.pages)
    parts: list[str] = []
    empty_pages = 0
    for page in reader.pages:
        chunk = (page.extract_text() or "").strip()
        if not chunk:
            empty_pages += 1
            continue
        parts.append(chunk)
    text = _normalize_pdf_text("\n\n".join(parts))
    return PdfExtractResult(
        text=text,
        page_count=page_count,
        empty_pages=empty_pages,
        raw_sha256=raw_sha,
        text_sha256=hashlib.sha256(text.encode("utf-8")).hexdigest(),
        content_type="application/pdf",
    )


def fetch_and_extract_pdf(url: str, *, timeout: float) -> tuple[PdfExtractResult, bytes]:
    payload, content_type = fetch_binary(url, timeout=timeout)
    result = extract_pdf_text(payload)
    if result.content_type == "non-pdf" and is_pdf_bytes(payload):
        result = PdfExtractResult(
            text=result.text,
            page_count=result.page_count,
            empty_pages=result.empty_pages,
            raw_sha256=result.raw_sha256,
            text_sha256=result.text_sha256,
            content_type=content_type or "application/pdf",
            ocr_pages=result.ocr_pages,
        )
    return result, payload


def _normalize_pdf_text(text: str) -> str:
    collapsed = re.sub(r"[ \t]+\n", "\n", text)
    collapsed = re.sub(r"\n{3,}", "\n\n", collapsed)
    return collapsed.strip()