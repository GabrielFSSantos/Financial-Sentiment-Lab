"""Consolidação científica B.41 — snapshot, crosswalk, readiness, visões."""

from __future__ import annotations

import json
from pathlib import Path

from modules.datasets.scripts.run_scientific_consolidation_b41 import (
    build_historical_crosswalk,
    build_input_manifest,
    readiness_from_artifacts,
)
from modules.datasets.scientific_corpus_views import (
    CandidateDocument,
    build_view_v3_evidence,
    build_view_v3_heuristic,
)


def test_readiness_no_go_not_overridden_by_ocr() -> None:
    manifest = {
        "validation": {"ids_match_expected": False},
        "snapshot_fail_closed": False,
    }
    views = {"V0": {"unit_count": 1}}
    r = readiness_from_artifacts(input_manifest=manifest, views=views, ocr_functional=False)
    assert r["gates"]["candidate_freeze"] == "NO_GO"
    assert r["decision"] == "NO_GO"


def test_readiness_conditional_when_only_ocr_missing() -> None:
    manifest = {"validation": {"ids_match_expected": True}, "snapshot_fail_closed": True}
    views = {"V0": {"unit_count": 1}}
    r = readiness_from_artifacts(input_manifest=manifest, views=views, ocr_functional=False)
    assert r["gates"]["candidate_freeze"] == "GO_CONDICIONAL"


def test_v3_temporal_coverage_uses_publication_dates() -> None:
    sha = "f" * 64
    docs = [
        CandidateDocument("a", "cvm_ipe", "r", None, "t", "2022-01-01", sha, 10, noticia="body"),
        CandidateDocument("b", "cvm_ipe", "r", None, "t", "2022-06-01", sha, 10, noticia="body"),
    ]
    groups = [
        {
            "text_sha256": sha,
            "source_combination": "cvm_ipe",
            "records": [{"record_id": "a"}, {"record_id": "b"}],
        }
    ]
    v3 = build_view_v3_heuristic(docs, groups)
    days = {u.get("representative_publication_date") for u in v3.units if u.get("representative_publication_date")}
    assert len(days) >= 2


def test_crosswalk_historical_only_count_matches_inventory_gap(tmp_path: Path) -> None:
    inv_path = Path("docs/research_trail/full_recollection_inventory_b39_20261210_001333.json")
    if not inv_path.is_file():
        return
    inv = json.loads(inv_path.read_text(encoding="utf-8"))
    cw = build_historical_crosswalk(inv)
    assert cw["definitive_120_missing_in_candidate"] == 3
    assert cw["population_475_missing_in_candidate"] == 12
    assert cw["official_v2_missing_in_candidate"] == 15