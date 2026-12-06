"""API pública MZIQ filemanager (Sabesp RI)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timezone
from enum import Enum
from typing import Any, Sequence
from zoneinfo import ZoneInfo

from modules.scrapers.core.http import fetch_post_json

_BASE = "https://api.mziq.com/mzfilemanager"
_SP = ZoneInfo("America/Sao_Paulo")


class MziqErrorKind(str, Enum):
    NETWORK = "network"
    INVALID_RESPONSE = "invalid_response"
    API_FAILURE = "api_failure"
    EMPTY_LEGITIMATE = "empty_legitimate"


@dataclass(frozen=True)
class MziqQueryError(Exception):
    kind: MziqErrorKind
    detail: str

    def __str__(self) -> str:
        return f"{self.kind.value}: {self.detail}"


@dataclass(frozen=True)
class RiDocumentRef:
    title: str
    category_internal: str
    published: date
    published_at_utc: str
    download_url: str
    file_id: str
    year: int

    @property
    def stable_id(self) -> str:
        return f"ri_{self.file_id}"


def _parse_published(raw: str) -> tuple[date | None, str]:
    text = str(raw or "").strip()
    if not text:
        return None, ""
    if "T" in text:
        try:
            dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            local = dt.astimezone(_SP)
            return local.date(), dt.isoformat()
        except ValueError:
            return None, ""
    try:
        return date.fromisoformat(text[:10]), text[:10]
    except ValueError:
        return None, ""


def _file_id_from_url(url: str) -> str:
    parts = [p for p in url.split("/") if p]
    for token in reversed(parts):
        if len(token) >= 8 and "?" not in token:
            return token.split("?")[0]
    return url


def _post_json_or_raise(url: str, payload: dict, *, timeout: float) -> dict:
    try:
        data = fetch_post_json(url, payload=payload, timeout=timeout)
    except Exception as exc:
        raise MziqQueryError(MziqErrorKind.NETWORK, str(exc)[:200]) from exc
    if not isinstance(data, dict):
        raise MziqQueryError(MziqErrorKind.INVALID_RESPONSE, "corpo não é objeto")
    return data


def list_category_years(
    company_id: str,
    categories: Sequence[str],
    *,
    language: str = "pt_BR",
    timeout: float = 60.0,
) -> list[int]:
    url = f"{_BASE}/company/{company_id}/categoryInternalName/document/language/years"
    payload = _post_json_or_raise(
        url,
        {"categoryInternalNames": list(categories), "language_code": language},
        timeout=timeout,
    )
    inner = payload.get("data")
    if inner is None:
        raise MziqQueryError(MziqErrorKind.API_FAILURE, str(payload)[:200])
    if not isinstance(inner, list):
        raise MziqQueryError(MziqErrorKind.INVALID_RESPONSE, "years não é lista")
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
    payload = _post_json_or_raise(
        url,
        {
            "year": year,
            "categories": list(categories),
            "language": language,
            "published": True,
        },
        timeout=timeout,
    )
    if payload.get("success") is False:
        raise MziqQueryError(MziqErrorKind.API_FAILURE, str(payload)[:200])
    if payload.get("success") is not True:
        raise MziqQueryError(MziqErrorKind.INVALID_RESPONSE, "success ausente")
    data = payload.get("data")
    if not isinstance(data, dict):
        return []
    metas: list[Any] = data.get("document_metas") or []
    docs: list[RiDocumentRef] = []
    for meta in metas:
        if not isinstance(meta, dict):
            continue
        link = str(meta.get("link_url") or meta.get("permalink") or "").strip()
        if not link:
            continue
        published, published_utc = _parse_published(str(meta.get("file_published_date", "")))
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
                published_at_utc=published_utc,
                download_url=link,
                file_id=_file_id_from_url(link),
                year=year,
            )
        )
    return docs