"""Isolamento: métricas de desenvolvimento não dependem da reserva."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from modules.experiment.campaign.temporal_reserve_policy import development_panel_only


def test_reserve_rows_do_not_change_dev_checksum(tmp_path: Path) -> None:
    corpus = tmp_path / "corpus"
    corpus.mkdir()
    split = {
        "external_holdout": {
            "status": "selected",
            "cutoff_date_inclusive": "2024-02-06",
            "corpus_date_max": "2024-04-30",
        }
    }
    (corpus / "split_manifest.json").write_text(json.dumps(split), encoding="utf-8")
    lock = {"execution_mode": "exploratory"}
    base = pd.DataFrame(
        {
            "period_end": ["2024-01-01", "2024-01-08", "2024-03-15"],
            "signal": [0.1, 0.2, 0.9],
        }
    )
    dev_a, _ = development_panel_only(base, corpus, lock)
    mutated = base.copy()
    mutated.loc[2, "signal"] = 999.0
    dev_b, _ = development_panel_only(mutated, corpus, lock)
    checksum_a = dev_a["signal"].sum()
    checksum_b = dev_b["signal"].sum()
    assert checksum_a == checksum_b