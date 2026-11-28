"""Testes do gate de qualidade textual."""

from __future__ import annotations

import pandas as pd

from modules.datasets.corpus_quality import (
    assess_text,
    passes_strict_corpus_gate,
)
from modules.datasets.corpus_prepare import build_exclusions


def test_body_ok_sabesp():
    q = assess_text(
        "Sabesp anuncia investimentos",
        "A Sabesp confirmou hoje um pacote de investimentos bilionários em saneamento "
        "com foco na região metropolitana de São Paulo, segundo comunicado à CVM.",
        url="https://exame.com/brasil/sabesp-investimentos",
    )
    assert q.evaluable_for_annotation
    assert q.evaluable_for_model
    assert "title_only" not in q.flags


def test_title_only():
    t = "Privatização da Sabesp começará em plenário"
    q = assess_text(t, t)
    assert not q.evaluable_for_annotation
    assert "title_only" in q.flags


def test_valor_paywall_heuristic():
    q = assess_text(
        "Estatais esbarram em financiamento",
        "Estatais esbarram em financiamento",
        url="https://valor.globo.com/publicacoes/especiais/saneamento/noticia/2024/03/28/x.ghtml",
    )
    assert not q.evaluable_for_annotation
    assert "valor_paywall_url" in q.flags or "title_only" in q.flags


def test_sheet_paywall_status():
    q = assess_text(
        "Título longo sobre Sabesp",
        "Corpo com informação suficiente sobre a Sabesp e tarifas " * 3,
        status_link_acesso="Paywall",
    )
    assert not q.evaluable_for_annotation


def test_strict_gate_rejects_empty():
    assert not passes_strict_corpus_gate("Só título", "")


def test_build_exclusions_uses_quality():
    frame = pd.DataFrame(
        [
            {"id": "a1", "data": "2024-01-01", "titulo": "X", "noticia": "X"},
            {"id": "a2", "data": "2024-01-01", "titulo": "Y", "noticia": "Y " * 50},
        ]
    )
    excl = build_exclusions(frame)
    reasons = set(excl["primary_reason"].astype(str))
    assert "title_only" in reasons or "body_missing" in reasons