"""Regressões do contrato assert_positive_discovery (offline)."""

from __future__ import annotations

import pytest

from tests.scrapers_live_support import assert_positive_discovery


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
                    "noticia": "A Sabesp informou que concluiu manutenção programada na rede de abastecimento.",
                    "data": "2024-01-10",
                }
            ],
            site_key="fixture",
            since="2023-01-01",
            until="2023-01-31",
        )


def test_positive_discovery_accepts_valid_record() -> None:
    assert_positive_discovery(
        [
            {
                "url": "https://example.com/sabesp-noticia",
                "titulo": "Sabesp conclui obra",
                "noticia": (
                    "A Companhia de Saneamento Básico do Estado de São Paulo (Sabesp) informou que "
                    "concluiu obras de manutenção na rede de distribuição na capital paulista."
                ),
                "data": "2023-01-15",
            }
        ],
        site_key="fixture",
        since="2023-01-01",
        until="2023-01-31",
    )