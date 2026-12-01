"""Manifesto DEFINITIVE pós-fechamento de população."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from modules.datasets.annotation_eligibility import assess_annotation_focus, campaign_status
from modules.datasets.corpus_quality import read_csv_dicts

_formation_root = os.environ.get("FSL_FORMATION_ROOT", "").strip()
MANIFEST = (
    Path(_formation_root) / "plans/mestrado_iti/sampling_manifest_OFFICIAL_20261201_DEFINITIVE.json"
    if _formation_root
    else Path()
)
STRICT = Path(__file__).resolve().parents[1] / "data/water_utilities_corpus/articles_strict_sabesp.csv"


@pytest.mark.skipif(not MANIFEST.is_file(), reason="manifest DEFINITIVE ausente")
def test_definitive_manifest_shape_and_keep() -> None:
    data = json.loads(MANIFEST.read_text(encoding="utf-8"))
    assert data.get("version") == "DEFINITIVE"
    assert not data.get("substitution_log")
    ids = data.get("news_ids") or []
    assert len(ids) == len(set(ids)) == 120
    by_id = {r["id"]: r for r in read_csv_dicts(STRICT)}
    for nid in ids:
        row = by_id[nid]
        v = assess_annotation_focus(
            row["titulo"],
            row["noticia"],
            fonte=row.get("fonte", ""),
            url=row.get("url", ""),
        )
        assert campaign_status(v) == "keep", f"{nid} {v.reason_code}"