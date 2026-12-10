"""Proveniência B.46 — agregação de linhas de sidecar e classificação de ausentes."""

from __future__ import annotations

import json

from modules.datasets.scripts.run_scientific_consolidation_b41 import _B39_INV
from modules.datasets.source_artifact_provenance import (
    build_source_artifact_provenance,
    classify_missing_sidecar_paths,
)
from modules.scrapers import PROJECT_ROOT


def test_sidecar_lines_sum_nested_counts():
    inv = json.loads(_B39_INV.read_text(encoding="utf-8"))
    payload = build_source_artifact_provenance(inv, stamp="test", wave="B46")
    run_rows = payload.get("campaign_runs_used") or []
    expected_lines = sum(
        int(sc.get("sidecar_line_count") or 0)
        for row in run_rows
        for sc in row.get("sidecars") or []
    )
    assert payload.get("sidecar_lines_enumerated") == expected_lines
    validation = payload.get("provenance_validation") or {}
    assert validation.get("missing_sidecar_paths_count", 0) >= 0
    assert "missing_sidecar_classification" in validation


def test_classify_missing_paths_buckets():
    sample = [
        "outputs/campaigns/x/scrape/meta/runs/a/b.jsonl",
        "data/campaigns/x/scrapers/runs/a/raw/missing.csv",
        "other/path",
    ]
    out = classify_missing_sidecar_paths(sample)
    assert out["missing_total"] == 3
    assert out["classification"]["outputs_scrape_meta_expected"] == 1