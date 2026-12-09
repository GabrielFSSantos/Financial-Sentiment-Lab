"""Validação pré-execução de manifestos complementares — Onda B.34."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import json
import pytest

from modules.scrapers import PROJECT_ROOT
from modules.scrapers.campaign.complementary_discovery import (
    SCHEMA_VERSION,
    search_hit_from_complementary_entry,
    validate_complementary_manifest_for_execution,
)
from modules.scrapers.schema.complementary_evidence import ComplementaryIndexEvidence
from modules.scrapers.sites.institutional_temporal import resolve_institutional_publication


def _base(**overrides) -> dict:
    doc = {
        "schema_version": SCHEMA_VERSION,
        "campaign_id": "sabesp_expansao_2026",
        "collection_round": "full_recollection_b11",
        "source": "agencia_brasil",
        "discovery_mode": "complementary_discovery",
        "provider": "test_fixture",
        "queried_at": "2026-12-09T18:00:00-03:00",
        "since": "2025-01-01",
        "until": "2025-03-31",
        "backlog_job_id": "agencia_brasil::2025-Q1::full_recollection_b11",
        "discovered_urls": [
            {
                "url": "https://agenciabrasil.ebc.com.br/economia/noticia/2025-01/exemplo",
                "publication_evidence": {
                    "date_iso": "2025-02-15",
                    "date_kind": "publication_date",
                    "precision": "day",
                    "confidence": "medium",
                    "limitations": "Data confirmada no índice editorial.",
                },
            }
        ],
    }
    doc.update(overrides)
    return doc


def test_b33_arsesp_manifest_rejected_for_execution() -> None:
    path = (
        PROJECT_ROOT
        / "configs/campaigns/sabesp_expansao_2026/datasets/complementary_discovery_arsesp_b33.json"
    )
    doc = json.loads(path.read_text(encoding="utf-8"))
    err = validate_complementary_manifest_for_execution(doc)
    assert err is not None
    assert "window" in err or "estimated" in err or "outside" in err or "incompatible" in err


def test_index_date_does_not_fill_hit_published() -> None:
    hit = search_hit_from_complementary_entry(
        {
            "url": "https://www.arsesp.sp.gov.br/x.pdf",
            "publication_evidence": {
                "date_iso": "2022-09-15",
                "date_kind": "index_date",
                "precision": "day",
                "confidence": "medium",
            },
        }
    )
    assert hit.published == ""


def test_confirmed_publication_inside_window_executable() -> None:
    assert validate_complementary_manifest_for_execution(_base()) is None


def test_confirmed_publication_outside_manifest_window() -> None:
    doc = _base()
    doc["discovered_urls"][0]["publication_evidence"]["date_iso"] = "2024-06-01"
    assert validate_complementary_manifest_for_execution(doc) == "publication_outside_manifest_window_at_0"


def test_estimated_publication_not_executable() -> None:
    doc = _base()
    doc["discovered_urls"][0]["publication_evidence"]["limitations"] = "Publicação estimada a partir da listagem."
    assert validate_complementary_manifest_for_execution(doc) == "estimated_publication_not_executable_at_0"


def test_signature_date_kind_not_executable() -> None:
    doc = _base()
    doc["discovered_urls"][0]["publication_evidence"]["date_kind"] = "signature_date"
    assert validate_complementary_manifest_for_execution(doc) == "non_publication_date_kind_at_0"


def test_effective_date_kind_not_executable() -> None:
    doc = _base()
    doc["discovered_urls"][0]["publication_evidence"]["date_kind"] = "effective_date"
    assert validate_complementary_manifest_for_execution(doc) == "non_publication_date_kind_at_0"


def test_2023_report_published_in_2024_window() -> None:
    doc = _base(
        since="2024-01-01",
        until="2024-03-31",
        backlog_job_id="arsesp::2024-Q1::full_recollection_b11",
        source="arsesp",
        discovered_urls=[
            {
                "url": "https://www.arsesp.sp.gov.br/Documentosgerais/incidentes_2023.pdf",
                "publication_evidence": {
                    "date_iso": "2024-02-10",
                    "date_kind": "publication_date",
                    "precision": "day",
                    "confidence": "medium",
                    "limitations": "Publicação no portal; período de referência do relatório é 2023.",
                },
            }
        ],
    )
    assert validate_complementary_manifest_for_execution(doc) is None


def test_retification_different_publication_date() -> None:
    doc = _base(
        source="arsesp",
        since="2022-09-01",
        until="2022-09-30",
        backlog_job_id="arsesp::2022-Q3::full_recollection_b11",
        discovered_urls=[
            {
                "url": "https://www.arsesp.sp.gov.br/LegislacaoArquivos/ldl12782022-RETIFICACAO.pdf",
                "recovery_mode": "diagnostic_fetch",
                "publication_evidence": {
                    "date_iso": "2022-09-15",
                    "date_kind": "index_date",
                    "precision": "day",
                    "confidence": "low",
                },
            },
            {
                "url": "https://www.arsesp.sp.gov.br/LegislacaoArquivos/ldl12782022-RETIFICACAO.pdf",
                "publication_evidence": {
                    "date_iso": "2022-09-20",
                    "date_kind": "publication_date",
                    "precision": "day",
                    "confidence": "medium",
                    "limitations": "Data da retificação no DO/índice oficial.",
                },
            },
        ],
    )
    doc["discovered_urls"] = [doc["discovered_urls"][1]]
    assert validate_complementary_manifest_for_execution(doc) is None


def test_quarter_job_incompatible_with_evidence() -> None:
    doc = _base()
    doc["backlog_job_id"] = "agencia_brasil::2025-Q4::full_recollection_b11"
    err = validate_complementary_manifest_for_execution(doc)
    assert err in {
        "publication_incompatible_with_backlog_job_at_0",
        "backlog_job_quarter_mismatch_manifest_window",
    }


def test_publication_beyond_operational_cutoff() -> None:
    doc = _base()
    doc["discovered_urls"][0]["publication_evidence"]["date_iso"] = "2026-12-15"
    assert validate_complementary_manifest_for_execution(doc) == "publication_beyond_operational_cutoff_at_0"


def test_diagnostic_only_manifest_not_executable() -> None:
    path = (
        PROJECT_ROOT
        / "configs/campaigns/sabesp_expansao_2026/datasets/"
        "complementary_discovery_cetesb_b33_successor.json"
    )
    doc = json.loads(path.read_text(encoding="utf-8"))
    assert validate_complementary_manifest_for_execution(doc) == "manifest_diagnostic_only_not_executable"


def test_diagnostic_fetch_skips_strict_publication_check() -> None:
    doc = _base(
        source="arsesp",
        since="2022-09-01",
        until="2022-09-30",
        backlog_job_id="arsesp::2022-Q3::full_recollection_b11",
        discovered_urls=[
            {
                "url": "https://www.arsesp.sp.gov.br/LegislacaoArquivos/ldl12782022-RETIFICACAO.pdf",
                "recovery_mode": "diagnostic_fetch",
                "publication_evidence": {
                    "date_iso": "2022-09-15",
                    "date_kind": "index_date",
                    "precision": "day",
                    "confidence": "low",
                },
            }
        ],
    )
    assert validate_complementary_manifest_for_execution(doc) is None


def test_window_boundary_inclusive() -> None:
    doc = _base(since="2025-02-01", until="2025-02-28")
    doc["discovered_urls"][0]["publication_evidence"]["date_iso"] = "2025-02-01"
    assert validate_complementary_manifest_for_execution(doc) is None
    doc["discovered_urls"][0]["publication_evidence"]["date_iso"] = "2025-02-28"
    assert validate_complementary_manifest_for_execution(doc) is None


def test_transport_to_institutional_resolution() -> None:
    hit = search_hit_from_complementary_entry(_base()["discovered_urls"][0])
    res = resolve_institutional_publication(
        url=hit.url,
        hit_published=hit.published,
        since_date=date(2025, 1, 1),
        until_date=date(2025, 3, 31),
        index_evidence=hit.index_evidence,
    )
    assert res.publication_iso == "2025-02-15"
    assert res.in_analysis_window is True


def test_pre_b33_index_date_candidate_rule_transport() -> None:
    ev = ComplementaryIndexEvidence(
        date_iso="2023-11-01",
        date_kind="index_date",
        precision="day",
        confidence="medium",
    )
    hit = search_hit_from_complementary_entry(
        {
            "url": "https://www.arsesp.sp.gov.br/LegislacaoArquivos/dl999.pdf",
            "publication_evidence": {
                "date_iso": "2023-11-01",
                "date_kind": "index_date",
                "precision": "day",
                "confidence": "medium",
            },
        }
    )
    assert hit.published == ""
    res = resolve_institutional_publication(
        url=hit.url,
        hit_published=hit.published,
        since_date=date(2023, 10, 1),
        until_date=date(2023, 10, 31),
        index_evidence=ev,
    )
    assert res.publication_iso is None