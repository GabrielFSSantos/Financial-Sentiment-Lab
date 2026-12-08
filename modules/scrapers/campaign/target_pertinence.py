"""Pertinência à entidade-alvo da campanha (triagem automatizada, não rotulação humana)."""

from __future__ import annotations

import re

_SABESP_SUBSTANTIVE = re.compile(
    r"\b(sabesp|companhia\s+de\s+saneamento\s+b[aá]sico\s+do\s+estado\s+de\s+s[aã]o\s+paulo)\b",
    re.I,
)
_SBSP3_TICKER = re.compile(r"\bsbsp3\b", re.I)
_OTHER_UTILITIES = re.compile(r"\b(copasa|csmg3|sanepar|sapr3|sapr4)\b", re.I)
_TICKER_LIST_CONTEXT = re.compile(
    r"\b(ibovespa|carteira\s+teorica|composi[cç][aã]o\s+do\s+ibovespa|pap[eé]is\s+que\s+subiram|pap[eé]is\s+que\s+cairam)\b",
    re.I,
)


def classify_campaign_row(
    *,
    empresa: str,
    body: str,
    titulo: str = "",
    target_entity: str = "Sabesp",
) -> dict[str, str]:
    """Retorna disposição compatível com integração P8."""
    emp = (empresa or "").strip()
    body_text = body or ""
    title_text = titulo or ""
    title_substantive = bool(_SABESP_SUBSTANTIVE.search(title_text))
    body_substantive = bool(_SABESP_SUBSTANTIVE.search(body_text))
    body_ticker_only = bool(_SBSP3_TICKER.search(body_text)) and not body_substantive
    title_ticker_only = bool(_SBSP3_TICKER.search(title_text)) and not title_substantive
    body_sabesp = body_substantive or (body_ticker_only and title_substantive)
    body_other = bool(_OTHER_UTILITIES.search(body_text))
    emp_target = emp.lower() == target_entity.lower()
    emp_other = emp.lower() in {"copasa", "sanepar"}

    if _TICKER_LIST_CONTEXT.search(body_text) and (
        body_ticker_only or title_ticker_only or not (body_substantive or title_substantive)
    ):
        return {
            "pertinence_disposition": "incidental_mention",
            "review_bucket": "pertinence_review",
            "target_view_eligible": "false",
            "note": "contexto_lista_cotacoes_sem_substantivo",
        }

    if (body_ticker_only or title_ticker_only) and not (body_substantive or title_substantive):
        return {
            "pertinence_disposition": "inconclusive",
            "review_bucket": "pertinence_review",
            "target_view_eligible": "false",
            "note": "ticker_sem_informacao_substantiva",
        }

    if title_substantive and not body_sabesp:
        body_sabesp = True

    if emp_other and not body_sabesp:
        return {
            "pertinence_disposition": "other_entity_primary",
            "review_bucket": "exclude_target_view",
            "target_view_eligible": "false",
            "note": "empresa_csv_outra_utilidade_sem_sabesp_no_corpo",
        }

    if body_sabesp and body_other:
        return {
            "pertinence_disposition": "multi_entity_target_substantive",
            "review_bucket": "target_view_ok",
            "target_view_eligible": "true",
            "note": "multientidade_com_sabesp_substantiva",
        }

    if body_sabesp and not body_other:
        return {
            "pertinence_disposition": "target_substantive",
            "review_bucket": "target_view_ok",
            "target_view_eligible": "true",
            "note": "heuristica_substantiva_corpo",
        }
    if emp_target and not body_sabesp:
        return {
            "pertinence_disposition": "inconclusive",
            "review_bucket": "pertinence_review",
            "target_view_eligible": "false",
            "note": "empresa_csv_sabesp_sem_corpo_substantivo",
        }

    if body_other:
        return {
            "pertinence_disposition": "other_entity_primary",
            "review_bucket": "exclude_target_view",
            "target_view_eligible": "false",
            "note": "outra_concessionaria_no_corpo",
        }

    return {
        "pertinence_disposition": "inconclusive",
        "review_bucket": "pertinence_review",
        "target_view_eligible": "false",
        "note": "pertinencia_automatica_inconclusiva",
    }


# Alias legado para relatórios B.9
classify_sabesp_campaign_row = classify_campaign_row