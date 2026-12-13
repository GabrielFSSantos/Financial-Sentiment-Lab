"""Trilha P7 imutável na consolidação (--only-consolidate)."""

from __future__ import annotations

import json
from pathlib import Path

from modules.datasets.scientific_wave_ops import build_backlog_summary_for_consolidate


def test_consolidate_backlog_summary_preserves_predecessor_actionable(
    tmp_path: Path, monkeypatch,
) -> None:
    import modules.datasets.scientific_wave_ops as ops

    trail = tmp_path / "docs/research_trail"
    trail.mkdir(parents=True)
    predecessor = "20261212_190409"
    (trail / f"p7_backlog_execution_b58_{predecessor}.json").write_text(
        json.dumps(
            {
                "jobs_remaining_actionable": 77,
                "jobs_total": 208,
                "jobs_by_coverage_state": {"discovery_incomplete": 132},
            }
        ),
        encoding="utf-8",
    )
    backlog = tmp_path / "data/campaigns/sabesp_expansao_2026/operational/historical_collection_backlog.json"
    backlog.parent.mkdir(parents=True)
    backlog.write_text(
        json.dumps({"collection_round": "full_recollection_b11", "jobs": []}),
        encoding="utf-8",
    )

    monkeypatch.setattr(ops, "_TRAIL", trail)
    monkeypatch.setattr(ops, "_OPERATIONAL_BACKLOG", backlog)
    monkeypatch.setattr(
        "modules.scrapers.scripts.historical_collection_backlog.count_actionable_jobs",
        lambda jobs, pass_modes=None: 57,
    )

    summary = build_backlog_summary_for_consolidate(
        wave_tag="b58",
        predecessor_stamp=predecessor,
    )
    assert summary["jobs_remaining_actionable"] == 77
    assert summary["operational_backlog_live"]["jobs_remaining_actionable"] == 57
    assert summary["trail_mode"] == "immutable_predecessor_plus_live_overlay"