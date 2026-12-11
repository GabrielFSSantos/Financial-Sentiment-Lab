from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from modules.datasets.expansion_wave_b51 import build_p6_benchmark_inventory_b51, build_p7_coverage_reconciliation_b51
from modules.datasets.exec_plan_evidence import load_exec_plan_evidence, resolve_trail_relpath
from modules.datasets.scientific_wave_ops import (
    materialize_coverage_matrix_successor,
    run_backlog_ops,
    summarize_matrix_diff,
)
from modules.scrapers.campaign.collection_execution_manifest import (
    campaign_effective_until,
    manifest_temporal_summary,
)
from modules.scrapers import PROJECT_ROOT


def test_campaign_effective_until_blocks_future_beyond_today() -> None:
    today = date(2026, 12, 10)
    eff = campaign_effective_until(today=today)
    assert eff <= today
    summary = manifest_temporal_summary()
    assert summary["observed_until"] <= summary["planned_end"]


def test_materialize_coverage_matrix_includes_collection_round(monkeypatch) -> None:
    seen: dict[str, str | None] = {}

    def fake_build_matrix(*, collection_round: str | None = None):
        seen["collection_round"] = collection_round
        return {
            "cells": [
                {
                    "source": "g1_economia",
                    "year": 2024,
                    "month": 1,
                    "consolidated_state": "not_executed",
                }
            ],
            "matrix_cells_content_sha256": "abc",
        }

    monkeypatch.setattr("modules.datasets.scientific_wave_ops.build_matrix", fake_build_matrix)
    stamp = "pytest_b51_matrix_round"
    out = resolve_trail_relpath(f"global_coverage_matrix_b51_recoleta_{stamp}.json")
    out.unlink(missing_ok=True)
    try:
        rel = materialize_coverage_matrix_successor(stamp, wave_tag="b51")
        written = json.loads(resolve_trail_relpath(rel).read_text(encoding="utf-8"))
        assert seen.get("collection_round") == "full_recollection_b11"
        assert written.get("collection_round") == "full_recollection_b11"
    finally:
        out.unlink(missing_ok=True)


def test_summarize_matrix_diff_detects_state_change() -> None:
    predecessor = {
        "cells": [
            {"source": "valor", "year": 2023, "month": 1, "consolidated_state": "not_executed"},
        ]
    }
    successor = {
        "cells": [
            {"source": "valor", "year": 2023, "month": 1, "consolidated_state": "complete_for_defined_routes"},
        ]
    }
    diff = summarize_matrix_diff(predecessor, successor)
    assert diff["changed_cells"] == 1


def test_p6_exame_acceptance_from_recounted() -> None:
    rel = "benchmark_inventory_individual_b50_20261210_210500.json"
    if not resolve_trail_relpath(rel).is_file():
        pytest.skip("inventário B50 ausente")
    ev = load_exec_plan_evidence(benchmark_inventory_relpath=rel)
    p6 = build_p6_benchmark_inventory_b51(ev, inventory_relpath=rel)
    br = p6.get("benchmark_reconciliation") or {}
    assert int(br.get("exame_inventory_acceptance_count") or 0) == int(
        br.get("exame_manifest_acceptance") or 0
    )


def test_p7_matrix_path_matches_successor() -> None:
    cov_rel = "global_coverage_matrix_b50_recoleta_20261210_210500.json"
    if not resolve_trail_relpath(cov_rel).is_file():
        pytest.skip("matriz B50 ausente")
    ev = load_exec_plan_evidence(coverage_matrix_relpath=cov_rel)
    p7 = build_p7_coverage_reconciliation_b51(ev, coverage_matrix_relpath=cov_rel)
    assert p7.get("coverage_matrix_path") == f"docs/research_trail/{cov_rel}"
    assert p7.get("temporal_cut") == manifest_temporal_summary()["observed_until"]


def test_run_backlog_ops_missing_backlog_is_error(tmp_path: Path, monkeypatch) -> None:
    missing = tmp_path / "missing_backlog.json"
    monkeypatch.setattr(
        "modules.datasets.scientific_wave_ops._OPERATIONAL_BACKLOG",
        missing,
    )
    result = run_backlog_ops(max_jobs=1, skip_run=True, dry_run=False)
    assert result.get("ok") is False
    assert result.get("error") == "operational_backlog_missing"


def test_dry_run_backlog_ops_ok(tmp_path: Path, monkeypatch) -> None:
    backlog = tmp_path / "historical_collection_backlog.json"
    backlog.write_text(
        json.dumps({"schema_version": "historical_collection_backlog_v2", "jobs": []}) + "\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "modules.datasets.scientific_wave_ops._OPERATIONAL_BACKLOG",
        backlog,
    )
    result = run_backlog_ops(max_jobs=1, skip_run=False, dry_run=True)
    assert result.get("ok") is True