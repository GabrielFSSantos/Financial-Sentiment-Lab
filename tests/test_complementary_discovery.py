"""Descoberta complementar — manifesto e validação."""

from __future__ import annotations

from modules.scrapers.campaign.complementary_discovery import (
    SCHEMA_VERSION,
    validate_complementary_manifest,
)


def test_validate_complementary_manifest_ok() -> None:
    doc = {
        "schema_version": SCHEMA_VERSION,
        "campaign_id": "sabesp_expansao_2026",
        "collection_round": "full_recollection_b11",
        "source": "agencia_brasil",
        "discovery_mode": "complementary_discovery",
        "provider": "test",
        "queried_at": "2026-12-09T10:00:00-03:00",
        "since": "2025-01-01",
        "until": "2025-12-31",
        "discovered_urls": [{"url": "https://agenciabrasil.ebc.com.br/economia/noticia/2025-01/x"}],
    }
    assert validate_complementary_manifest(doc) is None


def test_validate_rejects_wrong_discovery_mode() -> None:
    doc = {
        "schema_version": SCHEMA_VERSION,
        "campaign_id": "sabesp_expansao_2026",
        "collection_round": "full_recollection_b11",
        "source": "agencia_brasil",
        "discovery_mode": "native_discovery",
        "provider": "test",
        "queried_at": "2026-12-09T10:00:00-03:00",
        "since": "2025-01-01",
        "until": "2025-12-31",
        "discovered_urls": [],
    }
    assert validate_complementary_manifest(doc) == "discovery_mode_invalid"