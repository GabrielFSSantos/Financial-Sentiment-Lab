"""Pertinência à entidade-alvo da campanha (triagem automatizada, não rotulação humana)."""

from __future__ import annotations

import re

_SABESP_BODY = re.compile(
    r"\b(sabesp|companhia\s+de\s+saneamento\s+b[aá]sico\s+do\s+estado\s+de\s+s[aã]o\s+paulo|sbsp3)\b",
    re.I,
)
_OTHER_UTILITIES = re.compile(r"\b(copasa|csmg3|sanepar|sapr3|sapr4)\b", re.I)
_TICKER_LIST_CONTEXT = re.compile(
    r"\b(ibovespa|carteira\s+teorica|composi[cç][aã]o\s+do\s+ibovespa|pap[eé]is\s+que\s+subiram|pap[eé]is\s+que\s+cairam)\b",
    re.I,
)


def classify_campaign_row(
    *,
    empresa: str,
    body: str,
    target_entity: str = "Sabesp",
) -> dict[str, str]:
    """Retorna disposição compatível com integração P8."""
    emp = (empresa or "").strip()
    body_text = body or ""
    body_sabesp = bool(_SABESP_BODY.search(body_text))
    body_other = bool(_OTHER_UTILITIES.search(body_text))
    emp_target = emp.lower() == target_entity.lower()
    emp_other = emp.lower() in {"copasa", "sanepar"}

    if _TICKER_LIST_CONTEXT.search(body_text) and not body_sabesp:
        return {
            "pertinence_disposition": "incidental_mention",
            "review_bucket": "pertinence_review",
            "target_view_eligible": "false",
            "note": "contexto_lista_cotacoes_sem_substantivo",
        }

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

    if emp_target or body_sabesp:
        if not body_sabesp and emp_target:
            return {
                "pertinence_disposition": "inconclusive",
                "review_bucket": "pertinence_review",
                "target_view_eligible": "false",
                "note": "empresa_csv_sabesp_sem_corpo_substantivo",
            }
        return {
            "pertinence_disposition": "target_substantive",
            "review_bucket": "target_view_ok",
            "target_view_eligible": "true",
            "note": "heuristica_substantiva_corpo",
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