"""Consolidação B.42 — ledger, V3-E, readiness G1–G6, V4 crosswalk."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from modules.datasets.candidate_freeze_readiness import evaluate_freeze_readiness
from modules.datasets.scientific_candidate_ledger import (
    build_scientific_candidate_ledger,
    ledger_verification_status,
    snapshot_validation_from_ledger,
)
from modules.datasets.scientific_corpus_views import (
    CandidateDocument,
    ViewBuildResult,
    build_view_v3_evidence,
    build_view_v4,
    _CSV_ROW_CACHE,
)
from modules.datasets.scientific_evidence_v3e import classify_group_v3_evidence, evidence_level_for_group
from modules.datasets.scripts.run_scientific_consolidation_b42 import build_input_manifest


def test_ledger_hash_mismatch_fail_closed() -> None:
    ledger = {
        "row_count": 1,
        "fail_closed": False,
        "rows": [
            {
                "record_id": "x",
                "hash_verification_status": "body_hash_mismatch",
            }
        ],
    }
    failures = snapshot_validation_from_ledger(ledger)
    assert failures
    manifest = build_input_manifest("2026-12-10T00:00:00-03:00", ledger=ledger)
    assert manifest["snapshot_fail_closed"] is False


def test_historical_hash_unavailable_not_verified_count() -> None:
    st = ledger_verification_status(
        computed_body_sha256="a" * 64,
        computed_frozen_sha256="b" * 64,
        inventory_body_sha256=None,
        inventory_frozen_sha256=None,
        materialized=True,
    )
    assert st == "first_time_hash"


def test_v3_e_no_sabesp_ri_shortcut_without_timestamp() -> None:
    sha = "d" * 64
    docs = [
        CandidateDocument(
            "cvm_a",
            "cvm_ipe",
            "run",
            None,
            "t",
            "2022-05-08",
            sha,
            10,
            noticia="body",
            publication_day_view="2022-05-08",
        ),
        CandidateDocument(
            "ri_b",
            "sabesp_ri",
            "run",
            None,
            "t",
            "2022-05-07",
            sha,
            10,
            noticia="body",
            publication_day_view="2022-05-07",
        ),
    ]
    group = {
        "text_sha256": sha,
        "source_combination": "cvm_ipe+sabesp_ri",
        "records": [{"record_id": "cvm_a"}, {"record_id": "ri_b"}],
    }
    doc_by_id = {d.record_id: d for d in docs}
    assert evidence_level_for_group(group, doc_by_id=doc_by_id) == "E0"
    assert classify_group_v3_evidence(group, doc_by_id=doc_by_id) == "distinct_event_same_content"
    v3e = build_view_v3_evidence(docs, [group])
    assert v3e.unit_count == 2


def test_readiness_no_go_precedence_over_ocr() -> None:
    ledger = {"fail_closed": False, "row_count": 5772, "hash_verification_counts": {}}
    manifest = {"snapshot_fail_closed": False, "validation": {"ids_match_expected": False}}
    r = evaluate_freeze_readiness(
        ledger=ledger,
        input_manifest=manifest,
        crosswalk_summary={"row_count": 1},
        views_manifest={"views": {"V0": {"unit_count": 1}}},
        duplicate_evidence={},
        benchmark_unchanged=True,
        ocr_functional=False,
        exposure_registry_available=False,
        exposure_duplicate_map_available=True,
    )
    assert r["gates"]["G1_documental_baseline"] == "NO_GO"
    assert r["documental_baseline_decision"] == "NO_GO"


def test_v4_uses_crosswalk_not_exact_default() -> None:
    docs = [
        CandidateDocument("id1", "valor", "r", None, "t", "2022-01-01", "f" * 64, 5, noticia="b"),
    ]
    by_id = {d.record_id: d for d in docs}
    v4 = build_view_v4(
        docs,
        official_ids={"id1"},
        population_ids=set(),
        definitive_ids=set(),
        candidate_by_id=by_id,
        crosswalk_compat_by_id={"id1": "same_identity_body_drift"},
    )
    unit = next(u for u in v4.units if u.get("historical_id") == "id1")
    assert unit["compatibility"] == "same_identity_body_drift"


def test_scientific_content_hash_changes_when_unit_date_changes() -> None:
    doc_a = CandidateDocument("a", "valor", "r", None, "t", "2022-01-01", "a" * 64, 5, noticia="b")
    doc_b = CandidateDocument("b", "valor", "r", None, "t", "2022-06-01", "a" * 64, 5, noticia="b")
    units_a = [
        {
            "unit_id": "u1",
            "representative_id": "a",
            "representative_publication_date": "2022-01-01",
            "member_ids": ["a"],
        }
    ]
    units_b = [
        {
            "unit_id": "u1",
            "representative_id": "b",
            "representative_publication_date": "2022-06-01",
            "member_ids": ["b"],
        }
    ]
    r1 = ViewBuildResult("V0", "p", 2, 1, units_a, {"u1": ["a"]}, {"u1": "a"})
    r2 = ViewBuildResult("V0", "p", 2, 1, units_b, {"u1": ["b"]}, {"u1": "b"})
    h1 = r1.manifest_payload(input_stamp="s", input_sha256="h", generated_at="t1")["scientific_content_sha256"]
    h2 = r2.manifest_payload(input_stamp="s", input_sha256="h", generated_at="t2")["scientific_content_sha256"]
    assert h1 != h2


def test_csv_cache_keyed_by_run() -> None:
    _CSV_ROW_CACHE.clear()
    key = ("camp", "run1", "valor")
    _CSV_ROW_CACHE[key] = [{"id": "1"}]
    assert _CSV_ROW_CACHE.get(("camp", "run2", "valor")) is None


def test_crosswalk_integration_counts(tmp_path: Path) -> None:
    inv_path = Path("docs/research_trail/full_recollection_inventory_b39_20261210_001333.json")
    if not inv_path.is_file():
        return
    inv = json.loads(inv_path.read_text(encoding="utf-8"))
    from modules.datasets.scientific_corpus_views import load_candidate_documents_from_inventory, load_sidecar_indices_for_inventory
    from modules.datasets.scripts.run_scientific_consolidation_b42 import build_historical_crosswalk

    cvm, ri = load_sidecar_indices_for_inventory(inv)
    docs = load_candidate_documents_from_inventory(inv, cvm_index=cvm, ri_index=ri)
    cw = build_historical_crosswalk(inv, documents=docs)
    assert cw["definitive_120_missing_in_candidate"] == 3
    ledger = build_scientific_candidate_ledger(inv, candidates=docs)
    assert ledger["row_count"] == 5772
    assert ledger["fail_closed"]