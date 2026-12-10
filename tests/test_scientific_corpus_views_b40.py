"""Visões científicas V0–V4 — determinismo e mapeamento."""

from __future__ import annotations

from modules.datasets.scientific_corpus_views import (
    CandidateDocument,
    build_view_v0,
    build_view_v1,
    build_view_v2,
    build_view_v3,
)


def _doc(rid: str, source: str, day: str, sha: str) -> CandidateDocument:
    return CandidateDocument(
        record_id=rid,
        source=source,
        run_id="run_test",
        url=None,
        titulo=f"t-{rid}",
        data=day,
        body_sha256=sha,
        body_length=100,
    )


def test_v1_collapses_same_body() -> None:
    sha = "a" * 64
    docs = [
        _doc("cvm_a", "cvm_ipe", "2022-05-08", sha),
        _doc("ri_b", "sabesp_ri", "2022-05-07", sha),
    ]
    v1 = build_view_v1(docs)
    assert v1.unit_count == 1
    assert len(v1.document_to_representative) == 2


def test_v2_preserves_distinct_days() -> None:
    sha = "b" * 64
    docs = [
        _doc("d1", "cvm_ipe", "2022-01-01", sha),
        _doc("d2", "cvm_ipe", "2022-06-01", sha),
    ]
    v2 = build_view_v2(docs)
    assert v2.unit_count == 2


def test_v3_cross_channel_merge() -> None:
    sha = "c" * 64
    docs = [
        _doc("cvm_x", "cvm_ipe", "2022-05-08", sha),
        _doc("ri_y", "sabesp_ri", "2022-05-07", sha),
    ]
    groups = [
        {
            "text_sha256": sha,
            "source_combination": "cvm_ipe+sabesp_ri",
            "records": [{"record_id": "cvm_x"}, {"record_id": "ri_y"}],
        }
    ]
    v3 = build_view_v3(docs, groups)
    assert v3.unit_count == 1


def test_v0_identity_map_reversible() -> None:
    docs = [_doc("only", "g1_economia", "2023-01-01", "d" * 64)]
    v0 = build_view_v0(docs)
    uid = v0.document_to_unit["only"]
    assert v0.document_to_representative["only"] == "only"
    assert v0.membership_map[uid] == ["only"]


def test_v1_determinism_order_independent() -> None:
    sha = "e" * 64
    docs_a = [_doc("z_id", "valor", "2022-01-02", sha), _doc("a_id", "valor", "2022-01-01", sha)]
    docs_b = list(reversed(docs_a))
    r1 = build_view_v1(docs_a).representative_by_unit
    r2 = build_view_v1(docs_b).representative_by_unit
    assert r1 == r2