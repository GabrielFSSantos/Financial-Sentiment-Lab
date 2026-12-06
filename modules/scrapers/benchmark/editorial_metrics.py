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


def token_prf(reference: str, hypothesis: str) -> ExtractionScores:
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