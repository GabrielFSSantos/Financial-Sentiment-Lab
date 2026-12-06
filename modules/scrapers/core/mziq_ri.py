"""API pública MZIQ filemanager (Sabesp RI)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, timezone
from enum import Enum
from typing import Any, Mapping, Sequence
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

from modules.scrapers.core.http import fetch_post_json

_BASE = "https://api.mziq.com/mzfilemanager"
_SP = ZoneInfo("America/Sao_Paulo")
_UUID = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$",
    re.IGNORECASE,
)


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
    company_id: str
    api_file_id: str
    version_hint: str
    year: int
    identity_source: str

    @property
    def stable_id(self) -> str:
        if self.file_id:
            base = self.file_id
            if self.version_hint:
                return f"ri_{base}_{self.version_hint}"
            return f"ri_{base}"
        return f"ri_url_{abs(hash(self.download_url))}"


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


def file_id_from_api_meta(meta: Mapping[str, Any]) -> str:
    for key in (
        "file_id",
        "fileId",
        "document_id",
        "documentId",
        "id",
        "uuid",
    ):
        raw = str(meta.get(key) or "").strip()
        if raw and _UUID.match(raw):
            return raw.lower()
    return ""


def parse_mziq_download_url(
    url: str,
    *,
    expected_company_id: str = "",
) -> tuple[str, str, str]:
    """Retorna (company_id, file_id, version_hint) a partir da URL."""
    parsed = urlparse(str(url or "").strip())
    segments = [segment for segment in parsed.path.split("/") if segment]
    company_id = ""
    file_id = ""
    version_hint = ""
    if parsed.fragment:
        version_hint = parsed.fragment.lower()
    for segment in segments:
        token = segment.split("?")[0]
        if _UUID.match(token):
            if not company_id:
                company_id = token.lower()
            elif token.lower() != company_id:
                file_id = token.lower()
                break
    if expected_company_id and company_id and company_id != expected_company_id.lower():
        pass
    if not file_id:
        for segment in reversed(segments):
            token = segment.split("?")[0]
            if _UUID.match(token) and token.lower() != (expected_company_id or company_id).lower():
                file_id = token.lower()
                break
            if _UUID.match(token) and not company_id:
                company_id = token.lower()
    query_parts = []
    if parsed.query:
        for part in parsed.query.split("&"):
            if part.startswith("v=") or part.startswith("version="):
                query_parts.append(part.split("=", 1)[-1])
    if query_parts and not version_hint:
        version_hint = query_parts[0][:32]
    return company_id, file_id, version_hint


def resolve_file_identity(
    *,
    meta: Mapping[str, Any],
    download_url: str,
    company_id: str,
) -> tuple[str, str, str, str]:
    """Resolve file_id, company_id, version_hint, identity_source."""
    api_id = file_id_from_api_meta(meta)
    if api_id:
        url_company, _, version_hint = parse_mziq_download_url(
            download_url, expected_company_id=company_id
        )
        return api_id, company_id or url_company, version_hint, "api_meta"
    url_company, url_file, version_hint = parse_mziq_download_url(
        download_url, expected_company_id=company_id
    )
    if url_file:
        return url_file, company_id or url_company, version_hint, "url_path"
    return "", company_id or url_company, version_hint, "unresolved"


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
        file_id, resolved_company, version_hint, id_source = resolve_file_identity(
            meta=meta,
            download_url=link,
            company_id=company_id,
        )
        docs.append(
            RiDocumentRef(
                title=str(meta.get("file_title", "")).strip(),
                category_internal=category,
                published=published,
                published_at_utc=published_utc,
                download_url=link,
                file_id=file_id,
                company_id=resolved_company,
                api_file_id=file_id_from_api_meta(meta),
                version_hint=version_hint,
                year=year,
                identity_source=id_source,
            )
        )
    return docs