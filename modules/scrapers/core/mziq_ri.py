"""API pública MZIQ filemanager (Sabesp RI)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Sequence

from modules.scrapers.core.http import fetch_post_json

_BASE = "https://api.mziq.com/mzfilemanager"


@dataclass(frozen=True)
class RiDocumentRef:
    title: str
    category_internal: str
    published: date
    download_url: str
    file_id: str
    year: int

    @property
    def stable_id(self) -> str:
        return f"ri_{self.file_id}"


def _parse_published(raw: str) -> date | None:
    text = str(raw or "").strip()
    if not text:
        return None
    if "T" in text:
        try:
            return datetime.fromisoformat(text.replace("Z", "+00:00")).date()
        except ValueError:
            return None
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


def _file_id_from_url(url: str) -> str:
    parts = [p for p in url.split("/") if p]
    for token in reversed(parts):
        if len(token) >= 8 and "?" not in token:
            return token.split("?")[0]
    return url


def list_category_years(
    company_id: str,
    categories: Sequence[str],
    *,
    language: str = "pt_BR",
    timeout: float = 60.0,
) -> list[int]:
    url = f"{_BASE}/company/{company_id}/categoryInternalName/document/language/years"
    payload = fetch_post_json(
        url,
        payload={"categoryInternalNames": list(categories), "language_code": language},
        timeout=timeout,
    )
    inner = payload.get("data")
    if not isinstance(inner, list):
        return []
    years: list[int] = []
    for item in inner:
        try:
            years.append(int(item))
        except (TypeError, ValueError):
            continue
    return sorted(years)


def fetch_documents_for_year(
    company_id: str,
    *,
    year: int,
    categories: Sequence[str],
    language: str = "pt_BR",
    timeout: float = 60.0,
) -> list[RiDocumentRef]:
    url = f"{_BASE}/company/{company_id}/filter/categories/year/meta"
    payload = fetch_post_json(
        url,
        payload={
            "year": year,
            "categories": list(categories),
            "language": language,
            "published": True,
        },
        timeout=timeout,
    )
    if not payload.get("success"):
        return []
    data = payload.get("data") or {}
    metas: list[Any] = data.get("document_metas") or []
    docs: list[RiDocumentRef] = []
    for meta in metas:
        if not isinstance(meta, dict):
            continue
        link = str(meta.get("link_url") or meta.get("permalink") or "").strip()
        if not link:
            continue
        published = _parse_published(str(meta.get("file_published_date", "")))
        if published is None:
            continue
        category = str(
            meta.get("category_internal_name") or meta.get("internal_name") or ""
        )
        docs.append(
            RiDocumentRef(
                title=str(meta.get("file_title", "")).strip(),
                category_internal=category,
                published=published,
                download_url=link,
                file_id=_file_id_from_url(link),
                year=year,
            )
        )
    return docs