"""Smoke live — frentes C/D: conectividade separada de descoberta positiva."""

from __future__ import annotations

import pytest

from tests.scrapers_live_support import (
    assert_positive_discovery,
    campaign_scrapers_configuration,
    make_site_scraper,
)

# Janelas com evidência em source_discovery_live_b12_20261208.json (desenvolvimento autorizado).
POSITIVE_WINDOWS: dict[str, tuple[str, str]] = {
    "g1_economia": ("2023-01-01", "2023-01-31"),
    "valor": ("2024-03-01", "2024-03-31"),
    "agencia_brasil": ("2023-01-01", "2023-01-31"),
    "agencia_publica": ("2024-03-01", "2024-03-31"),
    "arsesp": ("2023-01-01", "2023-01-31"),
    "cetesb": ("2023-01-01", "2023-01-31"),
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

SITES_WITHOUT_AUTHORIZED_POSITIVE_WINDOW = frozenset({"sabesp_noticias", "midia_ninja", "mp_sp"})


def test_positive_discovery_contract_rejects_empty_list() -> None:
    with pytest.raises(AssertionError, match="0 registros elegíveis"):
        assert_positive_discovery(
            [],
            site_key="exame",
            since="2024-03-01",
            until="2024-03-31",
        )


@pytest.mark.network
@pytest.mark.parametrize("site_key", FRONTS_CD_SITES)
def test_fronts_cd_live_connectivity(project_root, site_key: str) -> None:
    if site_key in {"valor", "g1_economia"}:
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
    assert_positive_discovery(records, site_key=site_key, since=since, until=until)


@pytest.mark.network
@pytest.mark.parametrize("site_key", sorted(SITES_WITHOUT_AUTHORIZED_POSITIVE_WINDOW))
def test_fronts_cd_live_positive_pending(project_root, site_key: str) -> None:
    """Sem janela positiva auditada em B.12 — só conectividade; descoberta positiva fica pendente."""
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
        f"{site_key}: janela positiva não certificada na B.12 — "
        "descoberta obrigatória pendente de diagnóstico B.18+."
    )