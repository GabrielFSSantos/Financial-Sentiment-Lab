"""Validação temporal, backlog job e evidência — Onda B.35."""

from __future__ import annotations

import json

from modules.scrapers import PROJECT_ROOT
from modules.scrapers.campaign.complementary_discovery import (
    SCHEMA_VERSION,
    publication_limitations_conflict_with_date_iso,
    validate_complementary_manifest_for_execution,
    validate_effective_backlog_job_id,
)
from modules.scrapers.schema.complementary_evidence import ComplementaryIndexEvidence


def _base(**overrides) -> dict:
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
                "url": "https://agenciabrasil.ebc.com.br/economia/noticia/2025-01/x",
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


def test_backlog_job_wrong_source() -> None:
    doc = _base()
    assert validate_effective_backlog_job_id(doc, "arsesp::2025-Q1::full_recollection_b11") == "backlog_job_source_mismatch"


def test_backlog_job_malformed() -> None:
    doc = _base()
    assert validate_effective_backlog_job_id(doc, "agencia_brasil-2025-Q1") == "backlog_job_id_malformed"


def test_manifest_window_spans_quarters() -> None:
    doc = _base(since="2025-01-01", until="2025-06-30")
    assert validate_effective_backlog_job_id(doc, "agencia_brasil::2025-Q1::full_recollection_b11") == (
        "manifest_window_spans_quarters"
    )


def test_cli_compatible_job_revalidates() -> None:
    doc = _base()
    err = validate_complementary_manifest_for_execution(
        doc,
        backlog_job_id="agencia_brasil::2025-Q1::full_recollection_b11",
    )
    assert err is None


def test_incompatible_override_job_quarter() -> None:
    doc = _base()
    assert (
        validate_complementary_manifest_for_execution(
            doc, backlog_job_id="agencia_brasil::2025-Q4::full_recollection_b11"
        )
        == "backlog_job_quarter_mismatch_manifest_window"
    )


def test_publication_beyond_cutoff() -> None:
    doc = _base()
    doc["discovered_urls"][0]["publication_evidence"]["date_iso"] = "2026-12-15"
    assert validate_complementary_manifest_for_execution(doc) == "publication_beyond_operational_cutoff_at_0"


def test_ab_2022q2_b34_manifest_job_compatible() -> None:
    path = (
        PROJECT_ROOT
        / "configs/campaigns/sabesp_expansao_2026/datasets/complementary_discovery_agencia_brasil_2022q2_b34.json"
    )
    doc = json.loads(path.read_text(encoding="utf-8"))
    assert validate_effective_backlog_job_id(doc, str(doc["backlog_job_id"])) is None


def test_limitations_conflict_detected_when_dates_diverge() -> None:
    ev = ComplementaryIndexEvidence(
        date_iso="2022-06-02",
        date_kind="publication_date",
        precision="day",
        confidence="medium",
        limitations="Data Publicado em 01/06/2022 conforme página editorial.",
    )
    assert publication_limitations_conflict_with_date_iso(ev) is True
    corrected = ev.__class__(
        date_iso="2022-06-01",
        date_kind=ev.date_kind,
        precision=ev.precision,
        confidence=ev.confidence,
        limitations=ev.limitations,
    )
    assert publication_limitations_conflict_with_date_iso(corrected) is False


def test_hypothesis_index_date_not_executable() -> None:
    doc = _base()
    doc["discovered_urls"][0]["publication_evidence"] = {
        "date_iso": "2025-02-15",
        "date_kind": "index_date",
        "precision": "day",
        "confidence": "medium",
    }
    assert validate_complementary_manifest_for_execution(doc) == "non_publication_date_kind_at_0"


def test_window_before_campaign_plan() -> None:
    doc = _base(since="2022-01-01", until="2022-03-31", backlog_job_id="agencia_brasil::2022-Q1::full_recollection_b11")
    assert validate_effective_backlog_job_id(doc, doc["backlog_job_id"]) == "manifest_window_before_campaign_plan"