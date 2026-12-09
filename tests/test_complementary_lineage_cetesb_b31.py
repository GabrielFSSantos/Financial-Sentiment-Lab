"""Regressão B.31 — run complementar vazio não herda por fonte (§6.5)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from modules.scrapers import PROJECT_ROOT
from modules.scrapers.campaign.loader import write_run_manifest
from modules.scrapers.recollection.inventory import (
    _lineage_runs_for_job,
    build_full_recollection_inventory,
    iter_manifest_runs,
)
from modules.scrapers.schema.csv import write_csv
from types import SimpleNamespace


@pytest.fixture()
def cetesb_empty_complementary_fixture(tmp_path: Path, monkeypatch):
    import shutil

    campaign = "sabesp_expansao_2026"
    run_id = "wave_complementary_cetesb_fixture_empty_b31"
    shutil.copytree(
        PROJECT_ROOT / "configs/campaigns/sabesp_expansao_2026",
        tmp_path / "configs/campaigns/sabesp_expansao_2026",
        dirs_exist_ok=True,
    )
    monkeypatch.setattr("modules.scrapers.PROJECT_ROOT", tmp_path)
    monkeypatch.setattr("modules.scrapers.recollection.inventory.PROJECT_ROOT", tmp_path)
    monkeypatch.setattr("modules.scrapers.campaign.loader.PROJECT_ROOT", tmp_path)
    run_root = tmp_path / f"data/campaigns/{campaign}/scrapers/runs/{run_id}"
    run_root.mkdir(parents=True, exist_ok=True)
    raw = run_root / "raw"
    raw.mkdir(parents=True, exist_ok=True)
    write_csv(raw / "cetesb.csv", [])
    campaign_obj = SimpleNamespace(
        campaign_id=campaign,
        source_path=tmp_path / "configs/campaigns/sabesp_expansao_2026/campaign.yaml",
    )
    write_run_manifest(
        run_root,
        campaign=campaign_obj,
        config_sha256="0" * 64,
        run_id=run_id,
        planned_sites=("cetesb",),
        since="2025-03-01",
        until="2025-03-31",
        matrix_sites=("cetesb",),
        matrix_since="2025-03-01",
        matrix_until="2025-03-31",
        matrix_cells_planned=1,
        collection_round="full_recollection_b11",
        campaign_revision="b31_fixture",
        backlog_job_id=None,
        run_purpose="complementary_discovery",
    )
    data = json.loads((run_root / "run_manifest.json").read_text(encoding="utf-8"))
    data["discovery_mode"] = "complementary_discovery"
    data["source"] = "cetesb"
    (run_root / "run_manifest.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
    backlog = {
        "jobs": [
            {
                "job_id": "cetesb::2022-Q2::full_recollection_b11",
                "source": "cetesb",
                "since": "2022-04-01",
                "until": "2022-06-30",
                "collection_round": "full_recollection_b11",
                "execution_state": "queued",
                "coverage_state": "pending",
                "operational_disposition": "needs_retry",
                "attempts": 0,
            },
            {
                "job_id": "cetesb::2025-Q3::full_recollection_b11",
                "source": "cetesb",
                "since": "2025-07-01",
                "until": "2025-09-30",
                "collection_round": "full_recollection_b11",
                "execution_state": "queued",
                "coverage_state": "discovery_incomplete",
                "operational_disposition": "needs_retry",
                "attempts": 0,
            },
        ]
    }
    backlog_path = tmp_path / "backlog.json"
    backlog_path.write_text(json.dumps(backlog), encoding="utf-8")
    return backlog_path


def test_empty_complementary_run_not_attached_to_all_cetesb_jobs(
    cetesb_empty_complementary_fixture: Path,
) -> None:
    manifest_runs = list(iter_manifest_runs())
    manifest_run_ids = {r.run_id for r in manifest_runs}
    job = {
        "job_id": "cetesb::2022-Q2::full_recollection_b11",
        "source": "cetesb",
        "since": "2022-04-01",
        "until": "2022-06-30",
    }
    assert _lineage_runs_for_job(job, manifest_runs, manifest_run_ids=manifest_run_ids) == []

    payload = build_full_recollection_inventory(
        backlog_path=cetesb_empty_complementary_fixture,
        exclude_running=False,
    )
    comp = [
        j
        for j in payload.get("jobs") or []
        if str(j.get("source")) == "cetesb" and j.get("complementary_only")
    ]
    assert comp == []


def test_row_without_date_does_not_match_complementary_window(tmp_path: Path, monkeypatch) -> None:
    from modules.scrapers.recollection.inventory import _complementary_run_contributes_to_job

    campaign = "sabesp_expansao_2026"
    run_id = "wave_complementary_cetesb_nodate_b31"
    monkeypatch.setattr("modules.scrapers.recollection.inventory.PROJECT_ROOT", tmp_path)
    run_root = tmp_path / f"data/campaigns/{campaign}/scrapers/runs/{run_id}/raw"
    run_root.mkdir(parents=True)
    write_csv(
        run_root / "cetesb.csv",
        [
            {
                "id": "cetesb_nodate",
                "data": "",
                "empresa": "Sabesp",
                "setor": "",
                "ticker": "SBSP3",
                "titulo": "Sem data",
                "noticia": "A Sabesp investiu em obras de saneamento na região metropolitana.",
                "fonte": "CETESB",
                "url": "https://cetesb.sp.gov.br/example",
            }
        ],
    )
    assert not _complementary_run_contributes_to_job(
        run_id,
        source="cetesb",
        job_since="2022-04-01",
        job_until="2022-06-30",
    )