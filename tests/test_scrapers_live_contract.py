"""Regressões do contrato assert_positive_discovery (offline)."""

from __future__ import annotations

import pytest

from tests.scrapers_live_support import assert_positive_discovery


def _sabesp_body(suffix: str = "") -> str:
    return (
        "A Companhia de Saneamento Básico do Estado de São Paulo (Sabesp) informou que "
        "concluiu obras de manutenção na rede de distribuição na capital paulista."
        + suffix
    )


def test_positive_discovery_rejects_title_only_body() -> None:
    with pytest.raises(AssertionError, match="corpo idêntico ao título"):
        assert_positive_discovery(
            [
                {
                    "url": "https://example.com/a",
                    "titulo": "Sabesp anuncia obra",
                    "noticia": "Sabesp anuncia obra",
                    "data": "2023-01-15",
                }
            ],
            site_key="fixture",
            since="2023-01-01",
            until="2023-01-31",
        )


def test_positive_discovery_rejects_out_of_window_date() -> None:
    with pytest.raises(AssertionError, match="fora de"):
        assert_positive_discovery(
            [
                {
                    "url": "https://example.com/a",
                    "titulo": "Sabesp em janeiro",
                    "noticia": _sabesp_body(),
                    "data": "2024-01-10",
                }
            ],
            site_key="fixture",
            since="2023-01-01",
            until="2023-01-31",
        )


def test_positive_discovery_rejects_missing_title() -> None:
    with pytest.raises(AssertionError, match="título ausente"):
        assert_positive_discovery(
            [
                {
                    "url": "https://example.com/a",
                    "titulo": "",
                    "noticia": _sabesp_body(),
                    "data": "2023-01-15",
                }
            ],
            site_key="fixture",
            since="2023-01-01",
            until="2023-01-31",
        )


def test_positive_discovery_rejects_missing_date() -> None:
    with pytest.raises(AssertionError, match="data pública ausente"):
        assert_positive_discovery(
            [
                {
                    "url": "https://example.com/a",
                    "titulo": "Sabesp conclui obra",
                    "noticia": _sabesp_body(),
                    "data": "",
                }
            ],
            site_key="fixture",
            since="2023-01-01",
            until="2023-01-31",
        )


def test_positive_discovery_rejects_copasa_entity() -> None:
    with pytest.raises(AssertionError, match="pertinência Sabesp"):
        assert_positive_discovery(
            [
                {
                    "url": "https://example.com/copasa",
                    "titulo": "Copasa lucrou",
                    "noticia": (
                        "A Copasa informou resultado trimestral positivo em Minas Gerais "
                        "com foco na operação mineira e metas regionais de saneamento."
                    ),
                    "data": "2023-01-15",
                }
            ],
            site_key="fixture",
            since="2023-01-01",
            until="2023-01-31",
        )


def test_positive_discovery_sentinel_on_second_position() -> None:
    sentinel = "sabesp-noticia-esperada"
    assert_positive_discovery(
        [
            {
                "url": "https://example.com/outro",
                "titulo": "Outro",
                "noticia": _sabesp_body(" Extra."),
                "data": "2023-01-10",
            },
            {
                "url": f"https://example.com/path/{sentinel}/",
                "titulo": "Sabesp conclui obra",
                "noticia": _sabesp_body(),
                "data": "2023-01-15",
            },
        ],
        site_key="fixture",
        since="2023-01-01",
        until="2023-01-31",
        sentinel_url_substring=sentinel,
    )


def test_positive_discovery_rejects_wrong_sentinel_identity() -> None:
    with pytest.raises(AssertionError, match="sentinela esperada"):
        assert_positive_discovery(
            [
                {
                    "url": "https://example.com/not-sabesp-noticia-esperada-but-contains-substring",
                    "titulo": "Sabesp conclui obra",
                    "noticia": _sabesp_body(),
                    "data": "2023-01-15",
                }
            ],
            site_key="fixture",
            since="2023-01-01",
            until="2023-01-31",
            sentinel_url_substring="sabesp-noticia-esperada",
        )


def test_positive_discovery_accepts_valid_record() -> None:
    assert_positive_discovery(
        [
            {
                "url": "https://example.com/sabesp-noticia",
                "titulo": "Sabesp conclui obra",
                "noticia": _sabesp_body(),
                "data": "2023-01-15",
            }
        ],
        site_key="fixture",
        since="2023-01-01",
        until="2023-01-31",
    )


def test_positive_discovery_min_records_requires_enough_valid() -> None:
    with pytest.raises(AssertionError, match=r"<\s*2\)"):
        assert_positive_discovery(
            [
                {
                    "url": "https://example.com/one",
                    "titulo": "Sabesp um",
                    "noticia": _sabesp_body(),
                    "data": "2023-01-15",
                },
                {
                    "url": "https://example.com/bad",
                    "titulo": "Copasa",
                    "noticia": "Copasa sem relação com a Sabesp no corpo substantivo.",
                    "data": "2023-01-16",
                },
            ],
            site_key="fixture",
            since="2023-01-01",
            until="2023-01-31",
            min_records=2,
        )