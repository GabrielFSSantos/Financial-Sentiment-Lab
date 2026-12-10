"""Consolidação B.43 — aceitação, V3-E, datas efetivas, gates dependentes."""

from __future__ import annotations

import json

from modules.datasets.candidate_freeze_readiness import evaluate_freeze_readiness
from modules.datasets.scientific_acceptance import (
    adversarial_fail_examples,
    validate_ac01_baseline_identity,
    validate_ac04_v3e,
)
from modules.datasets.scientific_corpus_views import (
    CandidateDocument,
    ViewBuildResult,
    _count_temporal,
    build_view_v2,
    build_view_v2_normalized,
)
from modules.datasets.scientific_evidence_v3e import (
    classify_group_v3_evidence,
    evidence_level_for_group,
)


def test_v3_e_no_e3_with_single_timestamp_only() -> None:
    sha = "a" * 64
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
            publication_provenance={"publication_timestamp_utc": "2022-05-08T10:00:00Z"},
        ),
        CandidateDocument(
            "ri_b",
            "sabesp_ri",
            "run",
            None,
            "t",
            "2022-05-08",
            sha,
            10,
            noticia="body",
            publication_day_view="2022-05-08",
        ),
    ]
    group = {
        "text_sha256": sha,
        "source_combination": "cvm_ipe+sabesp_ri",
        "records": [
            {"record_id": "cvm_a", "cvm_protocol": "123"},
            {"record_id": "ri_b"},
        ],
    }
    doc_by_id = {d.record_id: d for d in docs}
    assert evidence_level_for_group(group, doc_by_id=doc_by_id) != "E3"
    assert classify_group_v3_evidence(group, doc_by_id=doc_by_id) == "distinct_event_same_content"


def test_v3_e_e3_requires_all_timestamps() -> None:
    sha = "b" * 64
    ts = {"publication_timestamp_utc": "2022-05-08T10:00:00Z", "publication_status": "proven", "publication_evidence": "publication_timestamp"}
    docs = [
        CandidateDocument("cvm_a", "cvm_ipe", "r", None, "t", "2022-05-08", sha, 5, publication_provenance=ts),
        CandidateDocument("ri_b", "sabesp_ri", "r", None, "t", "2022-05-08", sha, 5, publication_provenance=ts),
    ]
    group = {
        "text_sha256": sha,
        "source_combination": "cvm_ipe+sabesp_ri",
        "records": [{"record_id": "cvm_a"}, {"record_id": "ri_b"}],
    }
    doc_by_id = {d.record_id: d for d in docs}
    assert evidence_level_for_group(group, doc_by_id=doc_by_id) == "E3"


def test_count_temporal_uses_effective_date() -> None:
    units = [
        {"unit_effective_date": "2022-01-01", "representative_publication_day_view": "2022-06-01"},
        {"unit_effective_date": "2022-01-02", "representative_publication_day_view": "2022-06-02"},
    ]
    assert _count_temporal(units)["days_with_units"] == 2


def test_v2norm_days_use_effective_date_field() -> None:
    from modules.datasets.scientific_corpus_views import _apply_effective_dates
    from modules.datasets.scientific_unit_dates import POLICY_INVENTORY, POLICY_LOCAL_CIVIL, effective_day_for_v2_inventory

    docs = [
        CandidateDocument(
            "a",
            "valor",
            "r",
            None,
            "t",
            "2022-01-01",
            "f" * 64,
            5,
            publication_day_view="2022-01-01",
        ),
    ]
    v2 = build_view_v2(docs)
    v2n = build_view_v2_normalized(docs, day_policy="local_civil")
    _apply_effective_dates(v2, unit_date_policy=POLICY_INVENTORY, resolver=effective_day_for_v2_inventory)
    _apply_effective_dates(
        v2n,
        unit_date_policy=POLICY_LOCAL_CIVIL,
        resolver=lambda u: u.get("representative_publication_day_view"),
    )
    assert v2.units[0]["unit_effective_date"] == "2022-01-01"
    assert _count_temporal(v2.units)["days_with_units"] == 1


def test_ac01_detects_producer_lie() -> None:
    adv = adversarial_fail_examples()[1]
    assertions = validate_ac01_baseline_identity(
        ledger_rows=adv["ledger_rows"],
        input_manifest=adv["input_manifest"],
    )
    assert any(a["status"] == "FAIL" for a in assertions)


def test_ac01_fixture_index_shifted() -> None:
    adv = adversarial_fail_examples()[0]
    assertions = validate_ac01_baseline_identity(
        ledger_rows=adv["ledger_rows"],
        input_manifest={"snapshot_fail_closed": False, "temporal_cut": "2026-12-07"},
    )
    assert any(a["status"] == "FAIL" for a in assertions)


def test_g3_blocked_when_g1_no_go() -> None:
    ledger = {"fail_closed": False, "row_count": 5772}
    manifest = {"snapshot_fail_closed": False}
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
    assert r["gates"]["G3_candidate_freeze"] == "NO_GO"


def test_scientific_hash_includes_effective_date() -> None:
    units_a = [{"unit_id": "u1", "representative_id": "a", "unit_effective_date": "2022-01-01", "member_ids": ["a"]}]
    units_b = [{"unit_id": "u1", "representative_id": "a", "unit_effective_date": "2022-06-01", "member_ids": ["a"]}]
    r1 = ViewBuildResult("V0", "p", 1, 1, units_a, {"u1": ["a"]}, {"u1": "a"})
    r2 = ViewBuildResult("V0", "p", 1, 1, units_b, {"u1": ["a"]}, {"u1": "a"})
    h1 = r1.manifest_payload(input_stamp="s", input_sha256="h", generated_at="t1")["scientific_content_sha256"]
    h2 = r2.manifest_payload(input_stamp="s", input_sha256="h", generated_at="t2")["scientific_content_sha256"]
    assert h1 != h2