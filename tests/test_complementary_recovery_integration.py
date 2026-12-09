"""Integração — recuperação complementar até inventário (fixture isolada)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from modules.scrapers import PROJECT_ROOT
from modules.scrapers.campaign.complementary_discovery import SCHEMA_VERSION
from modules.scrapers.campaign.loader import write_run_manifest
from types import SimpleNamespace
from modules.scrapers.recollection.inventory import build_full_recollection_inventory
from modules.scrapers.schema.csv import CORPUS_COLUMNS, write_csv


@pytest.fixture()
def complementary_fixture(tmp_path: Path, monkeypatch):
    campaign = "sabesp_expansao_2026"
    run_id = "wave_complementary_fixture_b29"
    import shutil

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
    row = {
        "id": "agencia_brasil_fixture01",
        "data": "2025-07-15",
        "empresa": "Sabesp",
        "setor": "Saneamento",
        "ticker": "SBSP3",
        "titulo": "Sabesp após privatização registra desempenho",
        "noticia": "A Sabesp registrou evolução operacional após o marco regulatório da privatização em São Paulo.",
        "fonte": "Agência Brasil",
        "url": "https://agenciabrasil.ebc.com.br/economia/noticia/2025-07/fixture-sabesp",
    }
    raw = run_root / "raw"
    raw.mkdir(parents=True, exist_ok=True)
    write_csv(raw / "agencia_brasil.csv", [row])
    attempts_dir = run_root / "url_attempts"
    attempts_dir.mkdir(parents=True, exist_ok=True)
    (attempts_dir / "agencia_brasil_complementary.jsonl").write_text(
        json.dumps(
            {
                "url": row["url"],
                "site_key": "agencia_brasil",
                "outcome": "eligible",
                "record_id": row["id"],
                "query": "complementary_discovery",
                "detail": "fixture",
            }
        )
        + "\n",
        encoding="utf-8",
    )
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
        until="2025-09-30",
        matrix_sites=("agencia_brasil",),
        matrix_since="2025-07-01",
        matrix_until="2025-09-30",
        matrix_cells_planned=1,
        collection_round="full_recollection_b11",
        campaign_revision="b29_fixture",
        backlog_job_id="agencia_brasil::2025-Q3::full_recollection_b11",
        run_purpose="complementary_discovery",
    )
    manifest = run_root / "run_manifest.json"
    data = json.loads(manifest.read_text(encoding="utf-8"))
    data["discovery_mode"] = "complementary_discovery"
    manifest.write_text(json.dumps(data, indent=2), encoding="utf-8")
    backlog = {
        "jobs": [
            {
                "job_id": "agencia_brasil::2025-Q3::full_recollection_b11",
                "source": "agencia_brasil",
                "since": "2025-07-01",
                "until": "2025-09-30",
                "collection_round": "full_recollection_b11",
                "execution_state": "exited",
                "coverage_state": "discovery_incomplete",
                "operational_disposition": "needs_retry",
                "run_id": run_id,
            }
        ]
    }
    backlog_path = tmp_path / "backlog.json"
    backlog_path.write_text(json.dumps(backlog), encoding="utf-8")
    return backlog_path


def test_complementary_run_reaches_inventory_candidate_view(complementary_fixture: Path) -> None:
    payload = build_full_recollection_inventory(
        backlog_path=complementary_fixture,
        exclude_running=False,
    )
    reports = payload.get("jobs") or []
    job = next(r for r in reports if str(r.get("job_id", "")).startswith("agencia_brasil::2025-Q3"))
    merge = job.get("dedupe_merge") or {}
    assert int(merge.get("pertinent_target_view") or 0) >= 1
    assert int(merge.get("distinct_dedupe_keys") or 0) >= 1
    audited = payload["inventory_views"]["audited"]
    assert audited["global_metrics"]["distinct_record_ids"] >= 1
    assert job.get("coverage_state") == "discovery_incomplete"