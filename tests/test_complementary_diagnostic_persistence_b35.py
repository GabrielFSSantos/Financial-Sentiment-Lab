"""Persistência diagnóstica vs elegível — integração Onda B.35."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest
from types import SimpleNamespace

from modules.scrapers import PROJECT_ROOT
from modules.scrapers.campaign.complementary_discovery import (
    SCHEMA_VERSION,
    entry_is_diagnostic_fetch,
    manifest_is_diagnostic_only,
    normalize_url_entries,
    validate_complementary_manifest_for_execution,
)
from modules.scrapers.scripts import run_complementary_campaign_recovery as recovery_mod


def _eligible_manifest(**overrides) -> dict:
    doc = {
        "schema_version": SCHEMA_VERSION,
        "campaign_id": "sabesp_expansao_2026",
        "collection_round": "full_recollection_b11",
        "source": "agencia_brasil",
        "discovery_mode": "complementary_discovery",
        "provider": "test_fixture",
        "queried_at": "2026-12-09T20:00:00-03:00",
        "since": "2025-01-01",
        "until": "2025-03-31",
        "backlog_job_id": "agencia_brasil::2025-Q1::full_recollection_b11",
        "discovered_urls": [
            {
                "url": "https://agenciabrasil.ebc.com.br/economia/noticia/2025-01/eligible",
                "publication_evidence": {
                    "date_iso": "2025-02-15",
                    "date_kind": "publication_date",
                    "precision": "day",
                    "confidence": "medium",
                },
            }
        ],
    }
    doc.update(overrides)
    return doc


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
    prot = tmp_path / "configs/campaigns/sabesp_expansao_2026/benchmark/scientific_protection_manifest.json"
    data = json.loads(prot.read_text(encoding="utf-8"))
    data["strict_corpus_sha256"] = []
    data["corpus_sha256_blocklist"] = []
    prot.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return tmp_path


def _write_manifest(tmp_path: Path, doc: dict) -> Path:
    path = tmp_path / "configs/campaigns/sabesp_expansao_2026/datasets/complementary_manifest_b35.json"
    path.write_text(json.dumps(doc, indent=2), encoding="utf-8")
    return path


def _run_recovery(
    tmp_path: Path,
    manifest_path: Path,
    run_id: str,
    *,
    extra_argv: list[str] | None = None,
    record: dict | None = None,
) -> int:
    record = record or {
        "id": "agencia_brasil_fixture_b35",
        "data": "2025-02-15",
        "empresa": "Sabesp",
        "setor": "Saneamento",
        "ticker": "SBSP3",
        "titulo": "Fixture B35",
        "noticia": "A Sabesp apresentou indicadores operacionais após marco regulatório em São Paulo.",
        "fonte": "Agência Brasil",
        "url": "https://agenciabrasil.ebc.com.br/economia/noticia/2025-01/eligible",
    }

    class FakeScraper:
        def __init__(self, *_a, **_k):
            self.defaults = {}

        def _fetch_article(self, *_a, **_k):
            return record.copy(), "ok"

    argv = [
        "run_complementary_campaign_recovery",
        "--manifest",
        str(manifest_path),
        "--run-id",
        run_id,
    ] + (extra_argv or [])

    with patch.object(recovery_mod, "import_scraper", return_value=lambda *_a, **_k: FakeScraper()), patch.object(
        recovery_mod, "load_protection_for_development", return_value=None
    ), patch.object(recovery_mod, "load_scrapers_configuration") as mock_cfg, patch.object(
        recovery_mod.sys, "argv", argv
    ):
        mock_cfg.return_value.enabled_sites.return_value = [
            SimpleNamespace(adapter="modules.scrapers.sites.fake.FakeScraper")
        ]
        return recovery_mod.main()


def test_diagnostic_only_manifest_rejected_without_flag(recovery_env: Path) -> None:
    doc = _eligible_manifest()
    doc["execution_policy"] = "diagnostic_only"
    doc["discovered_urls"] = []
    path = _write_manifest(recovery_env, doc)
    assert validate_complementary_manifest_for_execution(doc) == "manifest_diagnostic_only_not_executable"
    code = _run_recovery(recovery_env, path, "wave_diag_no_flag_b35")
    assert code == 2


def test_diagnostic_only_manifest_with_flag_no_eligible_csv(recovery_env: Path) -> None:
    doc = _eligible_manifest()
    doc["execution_policy"] = "diagnostic_only"
    path = _write_manifest(recovery_env, doc)
    code = _run_recovery(
        recovery_env,
        path,
        "wave_diag_allowed_b35",
        extra_argv=["--allow-diagnostic-manifest"],
    )
    assert code == 0
    run_root = recovery_env / "data/campaigns/sabesp_expansao_2026/scrapers/runs/wave_diag_allowed_b35"
    csv_path = run_root / "raw" / "agencia_brasil.csv"
    body = csv_path.read_text(encoding="utf-8")
    assert body.strip().endswith("fonte,url") or body.count("\n") <= 1
    assert "agencia_brasil_fixture_b35" not in body


def test_diagnostic_fetch_valid_body_does_not_materialize_candidate(recovery_env: Path) -> None:
    doc = _eligible_manifest(
        discovered_urls=[
            {
                "url": "https://agenciabrasil.ebc.com.br/economia/noticia/2025-01/diag",
                "recovery_mode": "diagnostic_fetch",
                "publication_evidence": {
                    "date_iso": "2025-02-15",
                    "date_kind": "index_date",
                    "precision": "day",
                    "confidence": "low",
                },
            }
        ]
    )
    path = _write_manifest(recovery_env, doc)
    code = _run_recovery(recovery_env, path, "wave_diag_fetch_b35")
    assert code == 0
    run_root = recovery_env / "data/campaigns/sabesp_expansao_2026/scrapers/runs/wave_diag_fetch_b35"
    assert "agencia_brasil_fixture_b35" not in (run_root / "raw" / "agencia_brasil.csv").read_text(encoding="utf-8")
    ledger = [json.loads(ln) for ln in (run_root / "complementary_recovery_attempts.jsonl").read_text().splitlines()]
    assert ledger[0]["status"].startswith("diagnostic")


def test_mixed_manifest_eligible_only_in_csv(recovery_env: Path) -> None:
    doc = _eligible_manifest(
        discovered_urls=[
            {
                "url": "https://agenciabrasil.ebc.com.br/economia/noticia/2025-01/diag",
                "recovery_mode": "diagnostic_fetch",
                "publication_evidence": {
                    "date_iso": "2025-02-15",
                    "date_kind": "index_date",
                    "precision": "day",
                    "confidence": "low",
                },
            },
            _eligible_manifest()["discovered_urls"][0],
        ]
    )
    path = _write_manifest(recovery_env, doc)
    code = _run_recovery(recovery_env, path, "wave_mixed_b35")
    assert code == 0
    body = (
        recovery_env / "data/campaigns/sabesp_expansao_2026/scrapers/runs/wave_mixed_b35/raw/agencia_brasil.csv"
    ).read_text(encoding="utf-8")
    assert body.count("agencia_brasil_fixture_b35") == 1


def test_eligible_manifest_still_persists(recovery_env: Path) -> None:
    doc = _eligible_manifest()
    path = _write_manifest(recovery_env, doc)
    assert _run_recovery(recovery_env, path, "wave_eligible_b35") == 0
    body = (
        recovery_env / "data/campaigns/sabesp_expansao_2026/scrapers/runs/wave_eligible_b35/raw/agencia_brasil.csv"
    ).read_text(encoding="utf-8")
    assert "agencia_brasil_fixture_b35" in body


def test_diagnostic_matrix_summary_no_eligible(recovery_env: Path) -> None:
    doc = _eligible_manifest(
        discovered_urls=[
            {
                "url": "https://agenciabrasil.ebc.com.br/economia/noticia/2025-01/diag",
                "recovery_mode": "diagnostic_fetch",
                "publication_evidence": {
                    "date_iso": "2025-02-15",
                    "date_kind": "index_date",
                    "precision": "day",
                    "confidence": "low",
                },
            }
        ]
    )
    path = _write_manifest(recovery_env, doc)
    _run_recovery(recovery_env, path, "wave_diag_matrix_b35")
    meta = json.loads(
        (
            recovery_env
            / "outputs/campaigns/sabesp_expansao_2026/scrape/wave_diag_matrix_b35/matrix_summary.json"
        ).read_text(encoding="utf-8")
    )
    assert meta["operational"]["state"] == "no_eligible"


def test_normalize_preserves_recovery_mode() -> None:
    doc = _eligible_manifest(
        discovered_urls=[{"url": "https://agenciabrasil.ebc.com.br/x", "recovery_mode": "diagnostic_fetch"}]
    )
    row = normalize_url_entries(doc)[0]
    assert entry_is_diagnostic_fetch(row, doc)


def test_legacy_b34_conflict_manifest_blocked_after_b36_integration() -> None:
    path = (
        PROJECT_ROOT
        / "configs/campaigns/sabesp_expansao_2026/datasets/complementary_discovery_agencia_brasil_2024q3_b34.json"
    )
    doc = json.loads(path.read_text(encoding="utf-8"))
    assert (
        validate_complementary_manifest_for_execution(doc) == "publication_limitations_conflict_at_0"
    )


def test_diagnostic_entry_estimated_not_promoted_via_execution_gate() -> None:
    doc = _eligible_manifest(
        discovered_urls=[
            {
                "url": "https://agenciabrasil.ebc.com.br/economia/noticia/2025-01/est",
                "recovery_mode": "diagnostic_fetch",
                "publication_evidence": {
                    "date_iso": "2025-02-15",
                    "date_kind": "publication_date",
                    "precision": "day",
                    "confidence": "medium",
                    "limitations": "Publicação estimada a partir da listagem.",
                },
            }
        ]
    )
    assert validate_complementary_manifest_for_execution(doc) is None