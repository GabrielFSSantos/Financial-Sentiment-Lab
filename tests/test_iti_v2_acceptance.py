"""Aceite automático do plano ITI-v2."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from modules.experiment.campaign.iti_v2_acceptance import run_acceptance


def _seed_p02(corpus: Path) -> None:
    corpus.mkdir(parents=True, exist_ok=True)
    for name in (
        "corpus_manifest.json",
        "dedup_map.csv",
        "coverage_daily.csv",
        "selection_report.json",
    ):
        (corpus / name).write_text("{}", encoding="utf-8")
    (corpus / "articles_canonical.csv").write_text("id\nn1\n", encoding="utf-8")
    (corpus / "split_manifest.json").write_text(
        json.dumps({"external_holdout": {"status": "none"}}),
        encoding="utf-8",
    )


def test_acceptance_synthetic_fixture(tmp_path: Path) -> None:
    corpus = tmp_path / "p02"
    _seed_p02(corpus)
    ok, results = run_acceptance(corpus_dir=corpus, run_id=None)
    names = {r.name for r in results}
    assert any(n.startswith("P02:") for n in names)
    assert not ok


def test_acceptance_p02_and_configs(project_root: Path) -> None:
    corpus = project_root / "outputs/corpus_inventory/iti_v2_p02"
    if not (corpus / "corpus_manifest.json").is_file():
        pytest.skip("inventário iti_v2_p02 ausente neste clone (artifact local)")
    ok, results = run_acceptance(corpus_dir=corpus, run_id=None)
    failed = [r for r in results if not r.ok]
    assert ok, f"falhas: {[f.name for f in failed]}"