"""Linhagem complementar multitrimestre — fixture isolada."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from modules.scrapers import PROJECT_ROOT
from modules.scrapers.campaign.loader import write_run_manifest
from modules.scrapers.recollection.inventory import build_full_recollection_inventory
from modules.scrapers.schema.csv import write_csv
from types import SimpleNamespace


@pytest.fixture()
def complementary_multitrimestre_fixture(tmp_path: Path, monkeypatch):
    import shutil

    campaign = "sabesp_expansao_2026"
    run_id = "wave_complementary_fixture_multitrim_b30"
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
    rows = [
        {
            "id": "agencia_brasil_q3",
            "data": "2025-07-15",
            "empresa": "Sabesp",
            "setor": "Saneamento",
            "ticker": "SBSP3",
            "titulo": "Sabesp após privatização",
            "noticia": "A Sabesp registrou evolução operacional após marco regulatório em São Paulo.",
            "fonte": "Agência Brasil",
            "url": "https://agenciabrasil.ebc.com.br/economia/noticia/2025-07/fixture-q3",
        },
        {
            "id": "agencia_brasil_q1_2026",
            "data": "2026-03-20",
            "empresa": "Sabesp",
            "setor": "Saneamento",
            "ticker": "SBSP3",
            "titulo": "STF adia julgamento",
            "noticia": "Pedido de destaque no STF adiou julgamento sobre privatização da Sabesp.",
            "fonte": "Agência Brasil",
            "url": "https://agenciabrasil.ebc.com.br/justica/noticia/2026-03/fixture-q1",
        },
    ]
    (run_root / "raw").mkdir(parents=True, exist_ok=True)
    write_csv(run_root / "raw" / "agencia_brasil.csv", rows)
    campaign_obj = SimpleNamespace(
        campaign_id=campaign,
        source_path=tmp_path / "configs/campaigns/sabesp_expansao_2026/campaign.yaml",
    )
    write_run_manifest(
        run_root,
        campaign=campaign_obj,
        config_sha256="0" * 64,
        run_id=run_id,
        planned_sites=("agencia_brasil",),
        since="2025-07-01",
        until="2026-03-31",
        matrix_sites=("agencia_brasil",),
        matrix_since="2025-07-01",
        matrix_until="2026-03-31",
        matrix_cells_planned=2,
        collection_round="full_recollection_b11",
        campaign_revision="b30_fixture",
        backlog_job_id="agencia_brasil::2025-Q3::full_recollection_b11",
        run_purpose="complementary_discovery",
    )
    data = json.loads((run_root / "run_manifest.json").read_text(encoding="utf-8"))
    data["discovery_mode"] = "complementary_discovery"
    (run_root / "run_manifest.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
    backlog = {
        "jobs": [
            {
                "job_id": "agencia_brasil::2025-Q3::full_recollection_b11",
                "source": "agencia_brasil",
                "since": "2025-07-01",
                "until": "2025-09-30",
                "collection_round": "full_recollection_b11",
                "execution_state": "queued",
                "coverage_state": "discovery_incomplete",
                "operational_disposition": "needs_retry",
                "attempts": 0,
            },
            {
                "job_id": "agencia_brasil::2026-Q1::full_recollection_b11",
                "source": "agencia_brasil",
                "since": "2026-01-01",
                "until": "2026-03-31",
                "collection_round": "full_recollection_b11",
                "execution_state": "queued",
                "coverage_state": "pending",
                "operational_disposition": "needs_retry",
                "attempts": 0,
            },
        ]
    }
    backlog_path = tmp_path / "backlog.json"
    backlog_path.write_text(json.dumps(backlog), encoding="utf-8")
    return backlog_path


def test_multitrimestre_two_global_candidates(complementary_multitrimestre_fixture: Path) -> None:
    payload = build_full_recollection_inventory(
        backlog_path=complementary_multitrimestre_fixture,
        exclude_running=False,
    )
    jobs = {
        str(j.get("job_id")): j
        for j in payload.get("jobs") or []
        if str(j.get("source")) == "agencia_brasil"
    }
    assert int(jobs["agencia_brasil::2025-Q3::full_recollection_b11"]["dedupe_merge"]["pertinent_target_view"]) == 1
    assert int(jobs["agencia_brasil::2026-Q1::full_recollection_b11"]["dedupe_merge"]["pertinent_target_view"]) == 1
    audited = payload["inventory_views"]["audited"]["global_metrics"]
    assert audited["distinct_record_ids"] == 2