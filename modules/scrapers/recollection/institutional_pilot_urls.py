"""Classificação editorial de URLs de pilotos institucionais (sem reescrever JSON histórico)."""

from __future__ import annotations

import re
from datetime import date
from pathlib import PurePosixPath
from typing import Any
from urllib.parse import unquote, urlparse

from modules.scrapers.sites.institutional_temporal import resolve_institutional_publication

_LISTING_MARKERS = (
    "/sitepages/",
    "/paginas/busca.aspx",
    "/paginas/saneamento/tarifas-saneamento.aspx",
    "/paginas/saneamento/incidentes-interrupcoes-saneamento.aspx",
)
_DOC_EXTENSIONS = (".pdf", ".doc", ".docx", ".xls", ".xlsx")


def institutional_url_surface_kind(url: str) -> str:
    """Heurística: página de listagem/navegação vs artefato documental."""
    path = unquote(urlparse(str(url or "").strip()).path.lower())
    if not path or path == "/":
        return "unknown"
    if any(marker in path for marker in _LISTING_MARKERS):
        return "listing_page"
    if path.endswith(".aspx") and "/legislacaoarquivos/" not in path and "/documentosgerais/" not in path:
        if "deliberacoes" in path or "tarifas" in path or "incidentes" in path:
            return "listing_page"
    suffix = PurePosixPath(path).suffix.lower()
    if suffix in _DOC_EXTENSIONS:
        return "document_artifact"
    if "/legislacaoarquivos/" in path or "/documentosgerais/" in path:
        return "document_artifact"
    return "unknown_surface"


def classify_institutional_pilot_url(
    *,
    url: str,
    since: str,
    until: str,
    published: str = "",
) -> dict[str, Any]:
    """Distingue ``in_window`` estrito de candidatos sem data (undated ≠ in_window)."""
    since_d = date.fromisoformat(since[:10])
    until_d = date.fromisoformat(until[:10])
    surface = institutional_url_surface_kind(url)
    temporal = resolve_institutional_publication(
        url=url,
        hit_published=published or "",
        since_date=since_d,
        until_date=until_d,
        index_evidence=None,
    )
    has_publication_day = (
        temporal.precision == "day"
        and bool(temporal.publication_iso)
        and temporal.confidence != "low"
    )
    strict_in_window = bool(temporal.in_analysis_window and has_publication_day)
    if surface == "listing_page":
        strict_in_window = False
    disposition = "in_window_document_candidate"
    if surface == "listing_page":
        disposition = "listing_page_not_document"
    elif not has_publication_day and not temporal.publication_iso:
        disposition = "undated_not_in_window"
    elif temporal.in_analysis_window and not has_publication_day:
        disposition = "reference_period_only_not_in_window"
    elif not temporal.in_analysis_window:
        disposition = "dated_out_of_window"
    return {
        "url": url,
        "published_hint": (published or "")[:10],
        "surface_kind": surface,
        "temporal": {
            "publication_iso": temporal.publication_iso,
            "precision": temporal.precision,
            "date_type": temporal.date_type,
            "confidence": temporal.confidence,
            "evidence": temporal.evidence,
            "in_analysis_window": temporal.in_analysis_window,
        },
        "strict_in_window": strict_in_window,
        "disposition": disposition,
        "legacy_in_window_compat": bool(temporal.in_analysis_window or not has_publication_day),
    }