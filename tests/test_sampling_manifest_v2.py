"""Manifesto oficial v2 pós-auditoria de elegibilidade."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from modules.datasets.annotation_eligibility import assess_annotation_focus, campaign_status
from modules.datasets.corpus_quality import read_csv_dicts

import os

_formation_root = os.environ.get("FSL_FORMATION_ROOT", "").strip()
MANIFEST_V2 = (
    Path(_formation_root) / "plans/mestrado_iti/sampling_manifest_OFFICIAL_20261201_v2.json"
    if _formation_root
    else Path()
)
STRICT = Path(__file__).resolve().parents[1] / "data/water_utilities_corpus/articles_strict_sabesp.csv"


@pytest.mark.skipif(not MANIFEST_V2.is_file(), reason="manifest v2 ausente")
def test_manifest_v2_frozen_sample_shape() -> None:
    """v2 permanece versionado; elegibilidade canônica é validada no manifesto v3."""
    data = json.loads(MANIFEST_V2.read_text(encoding="utf-8"))
    ids = data.get("news_ids") or []
    assert len(ids) == len(set(ids)) == 120
    assert data.get("version") == "v2_post_eligibility_audit"


@pytest.mark.skipif(not MANIFEST_V2.is_file(), reason="manifest v2 ausente")
def test_manifest_v2_supersedes_v1() -> None:
    data = json.loads(MANIFEST_V2.read_text(encoding="utf-8"))
    assert data.get("supersedes") == "sampling_manifest_OFFICIAL_20261127.json"
    assert len(data.get("substitution_log") or []) >= 1


MANIFEST_V3 = (
    Path(_formation_root) / "plans/mestrado_iti/sampling_manifest_OFFICIAL_20261201_v3.json"
    if _formation_root
    else Path()
)


@pytest.mark.skipif(not MANIFEST_V3.is_file(), reason="manifest v3 ausente")
def test_manifest_v3_chain_and_keep() -> None:
    data = json.loads(MANIFEST_V3.read_text(encoding="utf-8"))
    assert data.get("supersedes") == "sampling_manifest_OFFICIAL_20261201_v2.json"
    assert data.get("version") == "v3_eligibility_refinement"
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