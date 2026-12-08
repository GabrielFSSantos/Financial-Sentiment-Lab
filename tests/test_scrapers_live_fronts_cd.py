"""Smoke live — frentes C/D: conectividade separada de descoberta positiva."""

from __future__ import annotations

import pytest

from tests.scrapers_live_support import (
    assert_positive_discovery,
    campaign_scrapers_configuration,
    make_site_scraper,
)

# Janelas com evidência certificada (sentinelas / live B.19 — desenvolvimento autorizado).
POSITIVE_WINDOWS: dict[str, tuple[str, str]] = {
    "g1_economia": ("2023-01-01", "2023-01-31"),
    "valor": ("2024-03-01", "2024-03-31"),
    "agencia_publica": ("2024-03-01", "2024-03-31"),
    "agencia_brasil": ("2026-08-01", "2026-08-31"),
    "arsesp": ("2022-07-01", "2022-07-31"),
    "midia_ninja": ("2026-07-01", "2026-07-31"),
}

# Jan/2023 Agência Brasil: candidatos B.12 não viraram documentos — diagnóstico, não certificação.
JAN2023_DIAGNOSTIC_SITES = frozenset({"agencia_brasil", "cetesb"})

SENTINEL_URL_HINTS: dict[str, str] = {
    "agencia_brasil": "sabesp-alivia-restricao-sobre-consumo-de-agua",
    "midia_ninja": "area-que-seria-lixao-em-sao-paulo-se-torna-assentamento-do-mst",
}

CONNECTIVITY_ANCHOR_SINCE = "2024-03-01"
CONNECTIVITY_ANCHOR_UNTIL = "2024-03-31"

FRONTS_CD_SITES = (
    "g1_economia",
    "valor",
    "agencia_brasil",
    "agencia_publica",
    "arsesp",
    "cetesb",
    "sabesp_noticias",
    "midia_ninja",
    "mp_sp",
)

SITES_WITHOUT_AUTHORIZED_POSITIVE_WINDOW = frozenset({"sabesp_noticias", "mp_sp"})


def test_positive_discovery_contract_rejects_empty_list() -> None:
    with pytest.raises(AssertionError, match=r"0 registros \(<1\)"):
        assert_positive_discovery(
            [],
            site_key="exame",
            since="2024-03-01",
            until="2024-03-31",
        )


@pytest.mark.network
@pytest.mark.parametrize("site_key", FRONTS_CD_SITES)
def test_fronts_cd_live_connectivity(project_root, site_key: str) -> None:
    if site_key in {"valor", "g1_economia", "sabesp_noticias"}:
        pytest.importorskip("playwright")
    configuration = campaign_scrapers_configuration(project_root, site_key=site_key)
    site = next(site for site in configuration.enabled_sites() if site.key == site_key)
    if not site.enabled:
        pytest.skip(f"{site_key} desabilitado na config")
    scraper = make_site_scraper(configuration, site)
    records = scraper.scrape(
        since=CONNECTIVITY_ANCHOR_SINCE,
        until=CONNECTIVITY_ANCHOR_UNTIL,
    )
    assert isinstance(records, list)


@pytest.mark.network
@pytest.mark.parametrize("site_key", tuple(POSITIVE_WINDOWS.keys()))
def test_fronts_cd_live_discovery_positive(project_root, site_key: str) -> None:
    if site_key in {"valor", "g1_economia"}:
        pytest.importorskip("playwright")
    since, until = POSITIVE_WINDOWS[site_key]
    configuration = campaign_scrapers_configuration(project_root, site_key=site_key)
    site = next(site for site in configuration.enabled_sites() if site.key == site_key)
    if not site.enabled:
        pytest.skip(f"{site_key} desabilitado na config")
    scraper = make_site_scraper(configuration, site)
    records = scraper.scrape(since=since, until=until)
    assert_positive_discovery(
        records,
        site_key=site_key,
        since=since,
        until=until,
        sentinel_url_substring=SENTINEL_URL_HINTS.get(site_key),
    )


@pytest.mark.network
@pytest.mark.parametrize("site_key", sorted(JAN2023_DIAGNOSTIC_SITES))
def test_fronts_cd_agencia_brasil_jan2023_not_certified(project_root, site_key: str) -> None:
    """Documenta que jan/2023 não possui documento positivo certificado (B.12 ≠ elegível)."""
    configuration = campaign_scrapers_configuration(project_root, site_key=site_key)
    site = next(site for site in configuration.enabled_sites() if site.key == site_key)
    scraper = make_site_scraper(configuration, site)
    records = scraper.scrape(since="2023-01-01", until="2023-01-31")
    if records:
        pytest.fail(
            f"{site_key}: jan/2023 retornou {len(records)} registros — recertificar janela POSITIVE_WINDOWS"
        )


@pytest.mark.network
@pytest.mark.parametrize("site_key", sorted(SITES_WITHOUT_AUTHORIZED_POSITIVE_WINDOW))
def test_fronts_cd_live_positive_pending(project_root, site_key: str) -> None:
    """Fontes sem sentinela positiva estável no manifesto — conectividade apenas."""
    if site_key == "sabesp_noticias":
        pytest.importorskip("playwright")
    configuration = campaign_scrapers_configuration(project_root, site_key=site_key)
    site = next(site for site in configuration.enabled_sites() if site.key == site_key)
    if not site.enabled:
        pytest.skip(f"{site_key} desabilitado na config")
    scraper = make_site_scraper(configuration, site)
    records = scraper.scrape(
        since=CONNECTIVITY_ANCHOR_SINCE,
        until=CONNECTIVITY_ANCHOR_UNTIL,
    )
    assert isinstance(records, list)
    pytest.skip(
        f"{site_key}: sentinela positiva ainda não certificada no manifesto benchmark (B.20)."
    )