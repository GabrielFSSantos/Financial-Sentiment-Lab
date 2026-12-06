"""Métricas editoriais reproduzíveis (requer referência explícita)."""

from __future__ import annotations

import re
from dataclasses import dataclass


def _normalize(text: str) -> list[str]:
    text = text.lower()
    text = re.sub(r"\s+", " ", text)
    return [t for t in re.findall(r"[\w%]+", text, flags=re.UNICODE) if len(t) > 1]


@dataclass(frozen=True)
class ExtractionScores:
    precision: float | None
    recall: float | None
    f1: float | None
    reference_tokens: int
    hypothesis_tokens: int
    true_positive_tokens: int
    method: str
    note: str


def token_set_prf(reference: str, hypothesis: str) -> ExtractionScores:
    ref = set(_normalize(reference))
    hyp = set(_normalize(hypothesis))
    if not ref:
        return ExtractionScores(
            precision=None,
            recall=None,
            f1=None,
            reference_tokens=0,
            hypothesis_tokens=len(hyp),
            true_positive_tokens=0,
            method="token_set_intersection",
            note="referência vazia — not_evaluable",
        )
    tp = len(ref & hyp)
    precision = tp / len(hyp) if hyp else 0.0
    recall = tp / len(ref)
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) else 0.0
    return ExtractionScores(
        precision=round(precision, 4),
        recall=round(recall, 4),
        f1=round(f1, 4),
        reference_tokens=len(ref),
        hypothesis_tokens=len(hyp),
        true_positive_tokens=tp,
        method="token_set_intersection",
        note="baseline assistido; não substitui alinhamento por parágrafo",
    )


# Alias histórico
token_prf = token_set_prf


def token_multiset_prf(reference: str, hypothesis: str) -> ExtractionScores:
    """Precisão/recall por contagem de tokens (preserva repetição)."""
    from collections import Counter

    ref_c = Counter(_normalize(reference))
    hyp_c = Counter(_normalize(hypothesis))
    if not ref_c:
        return ExtractionScores(
            precision=None,
            recall=None,
            f1=None,
            reference_tokens=sum(ref_c.values()),
            hypothesis_tokens=sum(hyp_c.values()),
            true_positive_tokens=0,
            method="token_multiset_intersection",
            note="referência vazia — not_evaluable",
        )
    tp = sum((ref_c & hyp_c).values())
    hyp_total = sum(hyp_c.values())
    ref_total = sum(ref_c.values())
    precision = tp / hyp_total if hyp_total else 0.0
    recall = tp / ref_total
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) else 0.0
    return ExtractionScores(
        precision=round(precision, 4),
        recall=round(recall, 4),
        f1=round(f1, 4),
        reference_tokens=ref_total,
        hypothesis_tokens=hyp_total,
        true_positive_tokens=tp,
        method="token_multiset_intersection",
        note="sensível a repetição indevida e perda de tokens",
    )