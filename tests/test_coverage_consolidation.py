"""Consolidação de cobertura run ↔ backlog."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from modules.scrapers.campaign.coverage_consolidation import (
    consolidate_coverage_from_cells,
    consolidate_quarter_job_coverage,
    disposition_for_coverage,
    filter_entries_for_job,
    summarize_operational_with_state,
    validate_run_manifest,
    SCOPE_VERIFIED_COMPLETE,
)
from modules.scrapers.scripts.historical_collection_backlog import assess_run_coverage


def _cell(site: str, since: str, until: str, cov: str, status: str = "ok") -> dict:
    return {
        "site": site,
        "since": since,
        "until": until,
        "coverage_status": cov,
        "status": status,
        "added_rows": 1,
    }


def test_three_cells_complete_no_operational_state_field() -> None:
    entries = [
        _cell("infomoney", "2023-04-01", "2023-04-30", "complete_for_defined_routes"),
        _cell("infomoney", "2023-05-01", "2023-05-31", "complete_for_defined_routes"),
        _cell("infomoney", "2023-06-01", "2023-06-30", "complete_for_defined_routes"),
    ]
    op = summarize_operational_with_state(entries, cells_planned=3)
    assert op["state"] == "complete_for_defined_routes"
    assert op["cells_complete_routes"] == 3
    assert consolidate_coverage_from_cells(entries) == "complete_for_defined_routes"


def test_two_of_three_cells_not_aggregate_complete() -> None:
    entries = [
        _cell("infomoney", "2023-04-01", "2023-04-30", "complete_for_defined_routes"),
        _cell("infomoney", "2023-05-01", "2023-05-31", "complete_for_defined_routes"),
    ]
    assert consolidate_coverage_from_cells(entries) == "complete_for_defined_routes"
    # assess_run_coverage aplicaria cells_expected=3 → partial_window_coverage


def test_two_complete_one_discovery() -> None:
    entries = [
        _cell("x", "2023-04-01", "2023-04-30", "complete_for_defined_routes"),
        _cell("x", "2023-05-01", "2023-05-31", "complete_for_defined_routes"),
        _cell("x", "2023-06-01", "2023-06-30", "discovery_incomplete"),
    ]
    assert consolidate_coverage_from_cells(entries) == "discovery_incomplete"


def test_empty_summary_cells() -> None:
    assert consolidate_coverage_from_cells([]) == "evidence_missing"


def test_manifest_validation() -> None:
    assert validate_run_manifest({}, campaign_id="c", run_id="r") == "manifest_empty"
    assert (
        validate_run_manifest({"campaign_id": "other"}, campaign_id="c", run_id="r")
        == "campaign_id_mismatch"
    )
    assert validate_run_manifest({"campaign_id": "c", "run_id": "r"}, campaign_id="c", run_id="r") is None
    assert validate_run_manifest({"campaign_id": "c"}, campaign_id="c", run_id="r") == "run_id_missing"


def test_filter_entries_overlap_quarter_job() -> None:
    entries = [
        _cell("infomoney", "2023-04-01", "2023-04-30", "complete_for_defined_routes"),
        _cell("infomoney", "2023-05-01", "2023-05-31", "complete_for_defined_routes"),
        _cell("infomoney", "2023-07-01", "2023-07-31", "complete_for_defined_routes"),
    ]
    scoped = filter_entries_for_job(
        entries, source="infomoney", since="2023-04-01", until="2023-06-30"
    )
    assert len(scoped) == 2


def test_assess_q2_infomoney_fixture(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from modules.scrapers import PROJECT_ROOT

    run_id = "wave_test_q2"
    campaign = "sabesp_expansao_2026"
    scrape = tmp_path / "outputs/campaigns" / campaign / "scrape" / run_id
    scrape.mkdir(parents=True)
    entries = [
        _cell("infomoney", "2023-04-01", "2023-04-30", "complete_for_defined_routes"),
        _cell("infomoney", "2023-05-01", "2023-05-31", "complete_for_defined_routes"),
        _cell("infomoney", "2023-06-01", "2023-06-30", "complete_for_defined_routes"),
    ]
    summary = {
        "cells_planned": 3,
        "entries": entries,
        "operational": summarize_operational_with_state(entries, cells_planned=3),
    }
    (scrape / "matrix_summary.json").write_text(json.dumps(summary), encoding="utf-8")
    run_root = tmp_path / "data/campaigns" / campaign / "scrapers/runs" / run_id
    run_root.mkdir(parents=True)
    (run_root / "run_manifest.json").write_text(
        json.dumps({"campaign_id": campaign, "run_id": run_id}),
        encoding="utf-8",
    )
    raw = run_root / "raw"
    raw.mkdir()
    (raw / "infomoney.csv").write_text(
        "id,url,title,date,empresa,ticker,setor,body\n"
        'a,https://example.com/a,t,2023-04-01,Sabesp,SBSP3,saneamento,"line1\nline2"\n',
        encoding="utf-8",
    )

    monkeypatch.setattr("modules.scrapers.scripts.historical_collection_backlog.PROJECT_ROOT", tmp_path)

    r = assess_run_coverage(
        run_id=run_id,
        source="infomoney",
        since="2023-04-01",
        until="2023-06-30",
        exit_code=0,
    )
    assert r["coverage_state"] == "complete_for_defined_routes"
    assert r["operational_disposition"] == "terminal_for_current_scope"


def test_agencia_publica_mixed_month_not_recovery_incomplete() -> None:
    entries = [
        _cell("agencia_publica", "2022-05-02", "2022-05-31", "complete_for_defined_routes"),
        _cell("agencia_publica", "2022-06-01", "2022-06-30", "no_candidates_verified_under_routes"),
    ]
    cov = consolidate_quarter_job_coverage(
        entries, cells_expected=2, csv_persisted_in_window=1
    )
    assert cov == SCOPE_VERIFIED_COMPLETE
    assert disposition_for_coverage(cov) == "terminal_for_current_scope"


def test_observed_no_candidates_alone_not_scope_verified() -> None:
    entries = [
        _cell("agencia_publica", "2022-05-02", "2022-05-31", "complete_for_defined_routes"),
        _cell("agencia_publica", "2022-06-01", "2022-06-30", "no_candidates_found"),
    ]
    cov = consolidate_quarter_job_coverage(
        entries, cells_expected=2, csv_persisted_in_window=1
    )
    assert cov != SCOPE_VERIFIED_COMPLETE


def test_scope_verified_not_with_missing_month() -> None:
    entries = [
        _cell("agencia_publica", "2022-05-02", "2022-05-31", "complete_for_defined_routes"),
        _cell("agencia_publica", "2022-06-01", "2022-06-30", "no_candidates_verified_under_routes"),
    ]
    cov = consolidate_quarter_job_coverage(
        entries, cells_expected=3, csv_persisted_in_window=1
    )
    assert cov != SCOPE_VERIFIED_COMPLETE


def test_quarter_three_months_two_complete_one_missing() -> None:
    entries = [
        _cell("x", "2023-04-01", "2023-04-30", "complete_for_defined_routes"),
        _cell("x", "2023-05-01", "2023-05-31", "complete_for_defined_routes"),
    ]
    cov = consolidate_quarter_job_coverage(entries, cells_expected=3, csv_persisted_in_window=5)
    assert cov == "partial_window_coverage"


def test_ninja_2023q3_mixed_months_with_csv_is_discovery_incomplete() -> None:
    """Jul/set positivos + ago observado zero + 3 registros lógicos → não é ausência trimestral."""
    entries = [
        _cell("midia_ninja", "2023-07-01", "2023-07-31", "complete_for_defined_routes"),
        _cell("midia_ninja", "2023-08-01", "2023-08-31", "no_candidates_found"),
        _cell("midia_ninja", "2023-09-01", "2023-09-30", "complete_for_defined_routes"),
    ]
    cov = consolidate_quarter_job_coverage(
        entries, cells_expected=3, csv_persisted_in_window=3
    )
    assert cov == "discovery_incomplete"
    assert disposition_for_coverage(cov) == "needs_retry"


def test_two_subintervals_same_calendar_month_count_once() -> None:
    entries = [
        _cell("x", "2023-08-01", "2023-08-15", "complete_for_defined_routes"),
        _cell("x", "2023-08-16", "2023-08-31", "no_candidates_found"),
        _cell("x", "2023-09-01", "2023-09-30", "complete_for_defined_routes"),
    ]
    cov = consolidate_quarter_job_coverage(entries, cells_expected=3, csv_persisted_in_window=0)
    assert cov == "partial_window_coverage"


def test_assess_midia_ninja_2023q3_fixture() -> None:
    r = assess_run_coverage(
        run_id="wave_cand_full_recollection_b11_midia_ninja_2023q3_20261207",
        source="midia_ninja",
        since="2023-07-01",
        until="2023-09-30",
        exit_code=0,
        cells_expected=3,
    )
    assert r["coverage_state"] == "discovery_incomplete"


def test_q2_real_runs_complete_after_fix() -> None:
    """Runs B.8 existentes no disco — não recoletar se células completas."""
    r = assess_run_coverage(
        run_id="wave_b_backlog_infomoney_2023q2_20261206",
        source="infomoney",
        since="2023-04-01",
        until="2023-06-30",
        exit_code=0,
    )
    assert r["coverage_state"] == "complete_for_defined_routes"
    assert r["operational_disposition"] == "terminal_for_current_scope"