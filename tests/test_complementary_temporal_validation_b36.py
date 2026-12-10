"""Validação temporal integrada e pós-fetch — Onda B.36."""

from __future__ import annotations

from datetime import date

import pytest

from modules.scrapers.campaign.complementary_discovery import (
    SCHEMA_VERSION,
    publication_limitations_conflict_with_date_iso,
    validate_complementary_manifest_for_execution,
    validate_recovered_complementary_row,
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


def test_limitations_conflict_blocks_execution_flow() -> None:
    doc = _base()
    doc["discovered_urls"][0]["publication_evidence"]["date_iso"] = "2024-04-18"
    doc["discovered_urls"][0]["publication_evidence"]["limitations"] = (
        "Data Publicado em 17/04/2024 conforme página editorial."
    )
    assert (
        validate_complementary_manifest_for_execution(doc)
        == "publication_limitations_conflict_at_0"
    )


def test_atualizacao_different_from_publication_not_conflict() -> None:
    ev = ComplementaryIndexEvidence(
        date_iso="2024-04-18",
        date_kind="publication_date",
        precision="day",
        confidence="medium",
        limitations="Atualizado em 19/04/2024; sem menção a Publicado em.",
    )
    assert publication_limitations_conflict_with_date_iso(ev) is False


def test_manifest_without_job_rejects_window_before_campaign() -> None:
    doc = _base(since="2022-01-01", until="2022-03-31")
    assert validate_complementary_manifest_for_execution(doc) == "manifest_window_before_campaign_plan"


def test_post_fetch_rejects_date_beyond_cutoff() -> None:
    entry = {"url": "https://agenciabrasil.ebc.com.br/x", "publication_evidence": {"date_iso": "2026-11-01"}}
    record = {"data": "2026-12-15", "noticia": "texto" * 20}
    err, _ = validate_recovered_complementary_row(
        entry=entry,
        record=record,
        manifest=_base(),
        since_d=date(2025, 1, 1),
        until_d=date(2025, 3, 31),
    )
    assert err == "post_fetch_publication_beyond_operational_cutoff"


def test_post_fetch_accepts_primary_date_over_manifest_hypothesis() -> None:
    entry = {
        "url": "https://agenciabrasil.ebc.com.br/geral/noticia/2022-06/sistema-cantareira",
        "publication_evidence": {
            "date_iso": "2022-06-02",
            "date_kind": "publication_date",
            "precision": "day",
            "confidence": "medium",
        },
    }
    record = {"data": "2022-06-01", "noticia": "Sabesp " * 30}
    err, meta = validate_recovered_complementary_row(
        entry=entry,
        record=record,
        manifest=_base(since="2022-05-02", until="2022-06-30"),
        since_d=date(2022, 5, 2),
        until_d=date(2022, 6, 30),
        backlog_job_id="agencia_brasil::2022-Q2::full_recollection_b11",
    )
    assert err is None
    assert meta.get("date_resolution") == "primary_page_over_manifest_hypothesis"


def test_post_fetch_rejects_out_of_window() -> None:
    entry = {"url": "https://agenciabrasil.ebc.com.br/x"}
    record = {"data": "2025-06-01", "noticia": "Sabesp " * 30}
    err, _ = validate_recovered_complementary_row(
        entry=entry,
        record=record,
        manifest=_base(),
        since_d=date(2025, 1, 1),
        until_d=date(2025, 3, 31),
    )
    assert err == "post_fetch_publication_outside_manifest_window"