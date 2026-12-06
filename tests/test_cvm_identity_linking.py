"""Vinculação determinística CVM."""

import hashlib

from modules.scrapers import PROJECT_ROOT
from modules.scrapers.benchmark.cvm_identity import (
    build_link_report,
    link_csv_row_to_revalidation,
    load_revalidation_index,
    record_id_from_stable_id,
)


def test_record_id_matches_collector_rule() -> None:
    stable = "ipe_01444310042024010453710510_1"
    expected = f"cvm_ipe_{hashlib.sha256(stable.encode()).hexdigest()[:12]}"
    assert record_id_from_stable_id(stable) == expected


def test_same_date_similar_length_does_not_swap() -> None:
    by_stable, by_record = load_revalidation_index(
        PROJECT_ROOT / "docs/research_trail/cvm_pdf_revalidation_20261206.json"
    )
    sid_a = "ipe_01444310042024010453710510_1"
    sid_b = "ipe_01444311042024010453710553_1"
    id_a = record_id_from_stable_id(sid_a)
    id_b = record_id_from_stable_id(sid_b)
    doc_a, m_a = link_csv_row_to_revalidation(
        row_id=id_a, url="", by_record_id=by_record, by_stable=by_stable
    )
    doc_b, m_b = link_csv_row_to_revalidation(
        row_id=id_b, url="", by_record_id=by_record, by_stable=by_stable
    )
    assert m_a == "record_id_stable_hash"
    assert m_b == "record_id_stable_hash"
    assert doc_a and doc_b and doc_a["stable_id"] != doc_b["stable_id"]


def test_historical_csv_all_37_linked() -> None:
    report = build_link_report(
        csv_path=PROJECT_ROOT
        / "data/campaigns/sabesp_expansao_2026/scrapers/runs/wave_b_cvm_pipeline_20261206b/raw/cvm_ipe.csv",
        revalidation_path=PROJECT_ROOT / "docs/research_trail/cvm_pdf_revalidation_20261206.json",
    )
    assert report["rows"] == 37
    assert report["linked_by_record_id"] == 37
    assert report["id_mismatches"] == []


def test_unknown_id_unlinked() -> None:
    by_stable, by_record = load_revalidation_index(
        PROJECT_ROOT / "docs/research_trail/cvm_pdf_revalidation_20261206.json"
    )
    doc, method = link_csv_row_to_revalidation(
        row_id="cvm_ipe_deadbeef0000",
        url="",
        by_record_id=by_record,
        by_stable=by_stable,
    )
    assert doc is None
    assert method == "unlinked"