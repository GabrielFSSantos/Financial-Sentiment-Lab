"""Data canônica complementar — Onda B.37."""

from __future__ import annotations

from datetime import date

import pytest

from modules.scrapers.campaign.complementary_discovery import (
    SCHEMA_VERSION,
    resolve_complementary_canonical_publication_date,
    validate_recovered_complementary_row,
)


def _base_manifest(**overrides) -> dict:
    doc = {
        "schema_version": SCHEMA_VERSION,
        "campaign_id": "sabesp_expansao_2026",
        "collection_round": "full_recollection_b11",
        "source": "agencia_brasil",
        "discovery_mode": "complementary_discovery",
        "provider": "test_fixture",
        "queried_at": "2026-12-10T10:00:00-03:00",
        "since": "2022-05-02",
        "until": "2022-06-30",
        "correction_policy": "publication_date_primary_page_b36",
    }
    doc.update(overrides)
    return doc


def test_primary_date_wins_over_manifest_hypothesis() -> None:
    entry = {
        "url": "https://agenciabrasil.ebc.com.br/geral/noticia/2022-06/x",
        "publication_evidence": {
            "date_iso": "2022-06-02",
            "date_kind": "publication_date",
            "precision": "day",
            "confidence": "medium",
        },
    }
    record = {"data": "2022-06-01", "noticia": "Sabesp " * 30}
    canonical, meta, err = resolve_complementary_canonical_publication_date(
        entry=entry, record=record, manifest=_base_manifest()
    )
    assert err is None
    assert canonical == "2022-06-01"
    assert meta.get("date_resolution") == "primary_page_over_manifest_hypothesis"


def test_arbitrary_correction_policy_rejected() -> None:
    entry = {"url": "https://agenciabrasil.ebc.com.br/x"}
    record = {"data": "2022-06-01", "noticia": "x" * 40}
    _, _, err = resolve_complementary_canonical_publication_date(
        entry=entry,
        record=record,
        manifest=_base_manifest(correction_policy="override_manifest_anyway"),
    )
    assert err == "correction_policy_unrecognized"


def test_validate_uses_canonical_not_manifest_override() -> None:
    entry = {
        "url": "https://agenciabrasil.ebc.com.br/geral/noticia/2022-06/x",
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
        manifest=_base_manifest(),
        since_d=date(2022, 5, 2),
        until_d=date(2022, 6, 30),
        backlog_job_id="agencia_brasil::2022-Q2::full_recollection_b11",
    )
    assert err is None
    assert meta.get("canonical_date_iso") == "2022-06-01"


def test_canonical_outside_window_rejected() -> None:
    entry = {"url": "https://agenciabrasil.ebc.com.br/x"}
    record = {"data": "2025-06-01", "noticia": "Sabesp " * 30}
    err, _ = validate_recovered_complementary_row(
        entry=entry,
        record=record,
        manifest=_base_manifest(since="2022-05-02", until="2022-06-30"),
        since_d=date(2022, 5, 2),
        until_d=date(2022, 6, 30),
    )
    assert err == "post_fetch_publication_outside_manifest_window"