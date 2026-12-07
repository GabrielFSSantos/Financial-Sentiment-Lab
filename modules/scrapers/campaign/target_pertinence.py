"""Triagem automatizada de pertinência à entidade-alvo (campanha Sabesp — genérico por parâmetro)."""

from __future__ import annotations

import re
from typing import Any

_SABESP_ALIASES = re.compile(
    r"\b(sabesp|companhia\s+de\s+saneamento\s+b[aá]sico\s+do\s+estado\s+de\s+s[aã]o\s+paulo|sbsp3)\b",
    re.I,
)
_OTHER_UTILITIES = re.compile(r"\b(copasa|csmg3|sanepar|sapr3|sapr4)\b", re.I)
_TICKER_LIST = re.compile(r"\b(ibovespa|carteira|ações|cot[aá][çc][aã]o)\b", re.I)


def classify_sabesp_campaign_row(
    *,
    empresa: str,
    body: str,
    target_entity: str = "Sabesp",
) -> dict[str, str]:
    """Disposição provisória automatizada — não substitui revisão humana."""
    emp = (empresa or "").strip()
    text = f"{emp}\n{body or ''}"
    has_sabesp = bool(_SABESP_ALIASES.search(text))
    has_other = bool(_OTHER_UTILITIES.search(text))
    body_only_sabesp = bool(_SABESP_ALIASES.search(body or ""))

    if emp.lower() in {"copasa", "sanepar"} and not body_only_sabesp:
        return {
            "pertinence_disposition": "other_utility_primary",
            "review_bucket": "pertinence_review",
            "note": "empresa_csv_sem_sabesp_substantiva_no_corpo",
        }
    if emp.lower() == target_entity.lower() or has_sabesp:
        if has_other and has_sabesp:
            return {
                "pertinence_disposition": "multi_entity_sabesp_substantive",
                "review_bucket": "eligible_provisional_automated",
                "note": "multientidade_com_sabesp",
            }
        if _TICKER_LIST.search(body or "") and not body_only_sabesp:
            return {
                "pertinence_disposition": "incidental_mention",
                "review_bucket": "pertinence_review",
                "note": "possivel_lista_cotacoes",
            }
        return {
            "pertinence_disposition": "sabesp_substantive",
            "review_bucket": "eligible_provisional_automated",
            "note": "heuristica_entidade_alvo",
        }
    if has_other:
        return {
            "pertinence_disposition": "other_utility_primary",
            "review_bucket": "pertinence_review",
            "note": "outra_concessionaria_sem_sabesp_clara",
        }
    return {
        "pertinence_disposition": "inconclusive",
        "review_bucket": "pertinence_review",
        "note": "pertinencia_nao_resolvida_automaticamente",
    }