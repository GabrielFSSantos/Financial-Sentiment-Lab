"""Testes de elegibilidade de foco Sabesp para anotação."""

from __future__ import annotations

from pathlib import Path

import pytest

from modules.datasets.annotation_eligibility import (
    assess_annotation_focus,
    campaign_status,
    is_pool_eligible,
)
from modules.datasets.corpus_quality import read_csv_dicts

ROOT = Path(__file__).resolve().parents[1]
STRICT = ROOT / "data/water_utilities_corpus/articles_strict_sabesp.csv"

import os

_formation_root = os.environ.get("FSL_FORMATION_ROOT", "").strip()
MANIFEST_V1 = (
    Path(_formation_root) / "plans/mestrado_iti/sampling_manifest_OFFICIAL_20261127.json"
    if _formation_root
    else Path()
)

REGRESSION_12_V3 = [
    "money_times_cbbe8e8e7c47",
    "money_times_490d756f3cb2",
    "money_times_78c6441facd3",
    "money_times_47218b7d6361",
    "money_times_75bd1bb9fa31",
    "money_times_6e34187219e7",
    "money_times_42891422cbd0",
    "money_times_e7834cd40f80",
    "money_times_dc8f76e678a3",
    "infomoney_cdab4116520a",
    "infomoney_edba1df77c5a",
    "valor_1783c80d115e",
]

SUSPECT_20 = [
    "g1_economia_b84278289c57",
    "infomoney_461116392126",
    "valor_969c4f2f9249",
    "g1_economia_af11a396c900",
    "money_times_108e2605dfde",
    "valor_dfe309ebb0cd",
    "money_times_9af0fbf6ee3b",
    "infomoney_e90b6c4fac3d",
    "money_times_58b0c2bd16d8",
    "infomoney_a13f95001aa5",
    "money_times_aee9469060b3",
    "money_times_e56e9284dad3",
    "valor_92c240e7b945",
    "valor_45cc88654585",
    "infomoney_1c450c52b2d2",
    "money_times_36600770db5d",
    "money_times_560a78bfbb9c",
    "valor_2f4ad1e236ac",
    "valor_873cde414631",
    "valor_831f79a44aeb",
]


def test_keep_direct_sabesp_fact():
    v = assess_annotation_focus(
        "Arsesp adia revisão tarifária da Sabesp",
        "A Arsesp adiou a revisão tarifária extraordinária da Sabesp "
        "para o próximo trimestre, conforme comunicado divulgado nesta terça.",
    )
    assert campaign_status(v) == "keep"


def test_replace_title_only():
    t = "Sabesp divulga resultado trimestral com lucro recorde no terceiro trimestre"
    v = assess_annotation_focus(t, t)
    assert campaign_status(v) == "replace"
    assert v.reason_code in {"title_only", "body_missing"}


def test_replace_comparator():
    v = assess_annotation_focus(
        "Sanepar: por que o BofA recomenda vender?",
        "O múltiplo EV/RAB da Sanepar é 0,56x vs 0,65x da Sabesp, segundo o relatório.",
    )
    assert campaign_status(v) == "replace"
    assert v.reason_code == "target_only_comparator"


def test_replace_news_digest_title():
    v = assess_annotation_focus(
        "Fundo imobiliário é destaque nos jornais nesta terça",
        "Leilão de FIIs – Money Times Privatização da Sabesp – Valor",
    )
    assert campaign_status(v) == "replace"


def test_pool_eligible():
    assert is_pool_eligible(
        "Sabesp investe R$ 1 bi",
        "A Sabesp anunciou investimentos bilionários em saneamento na Grande SP.",
    )


def test_swing_trade_recommendation_replace():
    by_id = {r["id"]: r for r in read_csv_dicts(STRICT)}
    row = by_id["money_times_8830de71c2e6"]
    v = assess_annotation_focus(
        row["titulo"],
        row["noticia"],
        fonte=row.get("fonte", ""),
        url=row.get("url", ""),
    )
    assert campaign_status(v) == "replace"
    assert v.reason_code in {"target_only_technical_trade", "target_only_swing_trade"}


def test_regression_12_v3_campaign_replace():
  by_id = {r["id"]: r for r in read_csv_dicts(STRICT)}
  for nid in REGRESSION_12_V3:
    row = by_id[nid]
    v = assess_annotation_focus(
      row["titulo"],
      row["noticia"],
      fonte=row.get("fonte", ""),
      url=row.get("url", ""),
    )
    assert campaign_status(v) == "replace", f"{nid} deveria ser replace ({v.reason_code})"


@pytest.mark.skipif(not MANIFEST_V1.is_file(), reason="manifest formation ausente")
def test_user_suspect_list_campaign_replace():
    import json

    by_id = {r["id"]: r for r in read_csv_dicts(STRICT)}
    for nid in SUSPECT_20:
        row = by_id[nid]
        v = assess_annotation_focus(
            row["titulo"],
            row["noticia"],
            fonte=row.get("fonte", ""),
            url=row.get("url", ""),
        )
        assert campaign_status(v) == "replace", f"{nid} deveria ser replace ({v.reason_code})"