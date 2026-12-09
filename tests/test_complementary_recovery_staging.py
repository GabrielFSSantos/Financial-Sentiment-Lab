"""Recuperação complementar — staging e finalização (mock fetch)."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest
from types import SimpleNamespace

from modules.scrapers import PROJECT_ROOT
from modules.scrapers.scripts import run_complementary_campaign_recovery as recovery_mod


@pytest.fixture()
def recovery_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    import shutil

    shutil.copytree(
        PROJECT_ROOT / "configs/campaigns/sabesp_expansao_2026",
        tmp_path / "configs/campaigns/sabesp_expansao_2026",
        dirs_exist_ok=True,
    )
    shutil.copy(PROJECT_ROOT / "configs/scrapers_expansion.yaml", tmp_path / "configs/scrapers_expansion.yaml")
    monkeypatch.setattr("modules.scrapers.PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(recovery_mod, "PROJECT_ROOT", tmp_path)
    manifest = {
        "schema_version": "complementary_discovery_v1",
        "campaign_id": "sabesp_expansao_2026",
        "collection_round": "full_recollection_b11",
        "source": "agencia_brasil",
        "discovery_mode": "complementary_discovery",
        "provider": "documented_public_web_index",
        "queried_at": "2026-12-09T14:00:00-03:00",
        "query": "fixture",
        "since": "2025-10-01",
        "until": "2025-12-31",
        "campaign_revision": "b31_fixture_staging",
        "discovered_urls": [
            {
                "url": "https://agenciabrasil.ebc.com.br/geral/noticia/2025-10/fixture-b31",
                "query": "fixture",
                "rank": 1,
                "publication_evidence": {
                    "date_iso": "2025-10-20",
                    "date_kind": "publication_date",
                    "precision": "day",
                    "confidence": "medium",
                    "limitations": "Fixture de teste com data confirmada.",
                },
            }
        ],
    }
    manifest_path = (
        tmp_path
        / "configs/campaigns/sabesp_expansao_2026/datasets/complementary_discovery_fixture_b31.json"
    )
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    prot = tmp_path / "configs/campaigns/sabesp_expansao_2026/benchmark/scientific_protection_manifest.json"
    data = json.loads(prot.read_text(encoding="utf-8"))
    data["strict_corpus_sha256"] = []
    data["corpus_sha256_blocklist"] = []
    prot.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return tmp_path, manifest_path


def test_complementary_recovery_staging_and_revision(recovery_env: tuple[Path, Path]) -> None:
    tmp_path, manifest_path = recovery_env
    run_id = "wave_complementary_fixture_staging_b31"
    record = {
        "id": "agencia_brasil_fixture_b31",
        "data": "2025-10-20",
        "empresa": "Sabesp",
        "setor": "Saneamento",
        "ticker": "SBSP3",
        "titulo": "Fixture B31",
        "noticia": "A Sabesp apresentou indicadores operacionais após marco regulatório em São Paulo.",
        "fonte": "Agência Brasil",
        "url": "https://agenciabrasil.ebc.com.br/geral/noticia/2025-10/fixture-b31",
    }

    class FakeScraper:
        def __init__(self, *_a, **_k):
            self.defaults = {}

        def _fetch_article(self, *_a, **_k):
            return record.copy(), "ok"

    with patch.object(recovery_mod, "import_scraper", return_value=lambda *_a, **_k: FakeScraper()), patch.object(
        recovery_mod, "load_protection_for_development", return_value=None
    ), patch.object(recovery_mod, "load_scrapers_configuration") as mock_cfg, patch.object(
        recovery_mod.sys,
        "argv",
        [
            "run_complementary_campaign_recovery",
            "--manifest",
            str(manifest_path),
            "--run-id",
            run_id,
        ],
    ):
        mock_cfg.return_value.enabled_sites.return_value = [
            SimpleNamespace(adapter="modules.scrapers.sites.fake.FakeScraper")
        ]
        assert recovery_mod.main() == 0
    run_root = tmp_path / f"data/campaigns/sabesp_expansao_2026/scrapers/runs/{run_id}"
    manifest = json.loads((run_root / "run_manifest.json").read_text(encoding="utf-8"))
    assert manifest.get("campaign_revision") == "b31_fixture_staging"
    assert not (run_root / "_staging_complementary").exists()
    csv_path = run_root / "raw" / "agencia_brasil.csv"
    assert csv_path.is_file()
    body = csv_path.read_text(encoding="utf-8")
    assert "agencia_brasil_fixture_b31" in body