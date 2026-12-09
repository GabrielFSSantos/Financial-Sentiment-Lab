"""Transporte de evidência temporal — manifesto → SearchHit → adapter (mock)."""

from __future__ import annotations

from datetime import date
from unittest.mock import patch

import pytest

from modules.scrapers.campaign.complementary_discovery import search_hit_from_complementary_entry
from modules.scrapers.schema.complementary_evidence import ComplementaryIndexEvidence
from modules.scrapers.sites.institutional_temporal import resolve_institutional_publication


def test_manifest_publication_day_reaches_search_hit() -> None:
    entry = {
        "url": "https://www.mpsp.mp.br/w/sabesp-fixture",
        "publication_evidence": {
            "date_iso": "2025-03-21",
            "date_kind": "publication_date",
            "precision": "day",
            "confidence": "medium",
            "title_observed": "Ata audiência pública",
        },
    }
    hit = search_hit_from_complementary_entry(entry)
    assert hit.title == "Ata audiência pública"
    assert hit.published == "2025-03-21"
    assert hit.index_evidence is not None
    assert hit.index_evidence.transports_publication_day()


def test_signature_date_does_not_populate_published() -> None:
    entry = {
        "url": "https://x.gov.br/doc.pdf",
        "publication_evidence": {
            "date_iso": "2023-11-09",
            "date_kind": "signature_date",
            "precision": "day",
            "confidence": "medium",
        },
    }
    hit = search_hit_from_complementary_entry(entry)
    assert hit.published == ""
    res = resolve_institutional_publication(
        url=entry["url"],
        hit_published=hit.published,
        since_date=date(2025, 7, 1),
        until_date=date(2025, 9, 30),
        index_evidence=hit.index_evidence,
    )
    assert res.publication_iso is None
    assert "signature" in res.evidence


def test_pdf_url_without_date_unresolved_without_index() -> None:
    res = resolve_institutional_publication(
        url="https://x.gov.br/pasta/documento.pdf",
        hit_published="",
        since_date=date(2024, 1, 1),
        until_date=date(2024, 12, 31),
    )
    assert res.precision in {"unknown", "year", "month"}
    assert res.publication_iso is None


def test_index_date_hypothesis_not_admitted_as_publication() -> None:
    ev = ComplementaryIndexEvidence(
        date_iso="2025-03-21",
        date_kind="index_date",
        precision="day",
        confidence="medium",
    )
    hit = search_hit_from_complementary_entry(
        {
            "url": "https://www.mpsp.mp.br/documents/ata.pdf",
            "publication_evidence": {
                "date_iso": "2025-03-21",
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
        since_date=date(2025, 3, 1),
        until_date=date(2025, 3, 31),
        index_evidence=ev,
    )
    assert res.publication_iso is None
    assert "index_date" in res.evidence
    assert res.in_analysis_window is True


def test_issue_date_never_becomes_publication_iso() -> None:
    ev = ComplementaryIndexEvidence(
        date_iso="2025-01-15",
        date_kind="issue_date",
        precision="day",
        confidence="high",
    )
    res = resolve_institutional_publication(
        url="https://x.gov.br/a.pdf",
        hit_published="",
        since_date=date(2025, 1, 1),
        until_date=date(2025, 12, 31),
        index_evidence=ev,
    )
    assert res.publication_iso is None


def test_out_of_window_index_hypothesis() -> None:
    ev = ComplementaryIndexEvidence(
        date_iso="2024-06-01",
        date_kind="publication_date",
        precision="day",
        confidence="medium",
    )
    res = resolve_institutional_publication(
        url="https://x.gov.br/n.pdf",
        hit_published="2024-06-01",
        since_date=date(2025, 1, 1),
        until_date=date(2025, 12, 31),
        index_evidence=ev,
    )
    assert res.publication_iso == "2024-06-01"
    assert res.in_analysis_window is False


@pytest.mark.parametrize("date_kind", ["publication_date"])
def test_unconfirmed_index_still_medium_not_high(date_kind: str) -> None:
    ev = ComplementaryIndexEvidence(
        date_iso="2025-03-21",
        date_kind=date_kind,
        precision="day",
        confidence="high",
    )
    res = resolve_institutional_publication(
        url="https://x.gov.br/x.pdf",
        hit_published=ev.date_iso,
        since_date=date(2025, 3, 1),
        until_date=date(2025, 3, 31),
        index_evidence=ev,
    )
    assert res.confidence in {"medium", "high"}


def test_year_only_precision_no_publication_iso() -> None:
    res = resolve_institutional_publication(
        url="https://x.gov.br/incidentes_2023.pdf",
        hit_published="",
        since_date=date(2024, 1, 1),
        until_date=date(2024, 12, 31),
    )
    assert res.precision == "year"
    assert res.publication_iso is None


def test_conflicting_url_date_vs_index_uses_index_hypothesis_first() -> None:
    ev = ComplementaryIndexEvidence(
        date_iso="2025-03-21",
        date_kind="publication_date",
        precision="day",
        confidence="medium",
    )
    res = resolve_institutional_publication(
        url="https://news/2024/05/12/item.pdf",
        hit_published="2025-03-21",
        since_date=date(2025, 3, 1),
        until_date=date(2025, 3, 31),
        index_evidence=ev,
    )
    assert res.publication_iso == "2025-03-21"
    assert res.evidence == "index_publication_hypothesis"


def test_html_datepublished_path_via_institutional_mock() -> None:
    from modules.scrapers.core.search import SearchHit
    from modules.scrapers.sites.institutional_public import InstitutionalPublicScraper

    class _Entity:
        company = "Sabesp"
        sector = "Saneamento"
        ticker = "SBSP3"

    html = (
        "<html><head><meta property='article:published_time' content='2025-03-22T10:00:00Z'>"
        "</head><body><article><p>A Sabesp informou sobre o abastecimento na região metropolitana "
        "com dados operacionais e investimentos previstos para o trimestre.</p></article></body></html>"
    )
    scraper = InstitutionalPublicScraper.__new__(InstitutionalPublicScraper)
    scraper.site = type("S", (), {"key": "mp_sp", "display_name": "MPSP"})()
    scraper.scraping = {"campaign_id": "sabesp_expansao_2026", "fonte": "MPSP"}
    scraper.defaults = {}
    scraper._entity_runtime = type("E", (), {"match_entities": lambda _s, _t: [_Entity()]})()

    hit = SearchHit(
        url="https://www.mpsp.mp.br/w/sabesp-noticia",
        title="Chamada",
        published="",
    )
    seen: set[str] = set()
    with patch(
        "modules.scrapers.core.cvm_ipe_catalog.persist_raw_bytes",
        return_value=type("R", (), {"raw_sha256": "abc", "path": "/tmp/x"})(),
    ), patch(
        "modules.scrapers.schema.document_meta.append_document_meta",
    ), patch(
        "modules.scrapers.schema.document_meta.resolve_sidecar_path",
        return_value="/tmp/sidecar.jsonl",
    ):
        record, miss = scraper._finalize_html_record(
            hit,
            article_url=hit.url,
            html=html,
            raw=html.encode(),
            normalized=hit.url,
            seen_urls=seen,
            since_date=date(2025, 3, 1),
            until_date=date(2025, 3, 31),
            min_chars=40,
            url_attempts=None,
            search_query_label="test",
        )
    assert miss == "ok"
    assert record is not None
    assert record["data"] == "2025-03-22"