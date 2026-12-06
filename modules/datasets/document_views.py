"""Views documentais reproduzíveis (expansão corpus — sem promover release)."""

from __future__ import annotations

from enum import Enum


class DocumentView(str, Enum):
    JOURNALISTIC_CORE = "journalistic_core"
    INSTITUTIONAL_CORPORATE = "institutional_corporate"
    INSTITUTIONAL_PUBLIC = "institutional_public"
    CONTEXTUAL_OPINION = "contextual_opinion"
    QUARANTINE = "quarantine"
    AUDIOVISUAL = "audiovisual"


_OPINION_MARKERS = (
    "coluna",
    "opinião",
    "opiniao",
    "editorial",
    "blog",
)


def classify_document_view(
    *,
    fonte: str,
    url: str = "",
    genre_hint: str = "",
    eligibility_quarantine: bool = False,
    extraction_failed: bool = False,
    doc_type_hint: str = "",
) -> DocumentView:
    if extraction_failed or eligibility_quarantine:
        return DocumentView.QUARANTINE
    genre = (genre_hint or "").lower()
    u = (url or "").lower()
    f = (fonte or "").lower()
    if any(m in genre for m in _OPINION_MARKERS):
        return DocumentView.CONTEXTUAL_OPINION
    dtype = (doc_type_hint or "").lower()
    if dtype in {"cvm_ipe", "sabesp_ri", "institutional_corporate"}:
        return DocumentView.INSTITUTIONAL_CORPORATE
    if "rad.cvm.gov.br" in u or "dados.cvm.gov.br" in u:
        return DocumentView.INSTITUTIONAL_CORPORATE
    if "mziq.com" in u or "api.mziq.com" in u:
        return DocumentView.INSTITUTIONAL_CORPORATE
    if "ri.sabesp" in u or "sabesp.com.br/ri" in u:
        return DocumentView.INSTITUTIONAL_CORPORATE
    if "central-noticias" in u or "utilidade-publica" in u:
        return DocumentView.INSTITUTIONAL_CORPORATE
    if "sabesp" in f and ("notícias" in f or "noticias" in f or "utilidade" in f):
        return DocumentView.INSTITUTIONAL_CORPORATE
    if "cvm" in f and "ipe" in f:
        return DocumentView.INSTITUTIONAL_CORPORATE
    if any(
        k in f or k in u
        for k in (
            "arsesp",
            "cetesb",
            "ministério público",
            "ministerio publico",
            "mpf",
            "mpsp",
        )
    ):
        return DocumentView.INSTITUTIONAL_PUBLIC
    if "ninja" in f and "/tv/" in u:
        return DocumentView.AUDIOVISUAL
    return DocumentView.JOURNALISTIC_CORE