"""Temporalidade institucional — sem 31/12 artificial."""

from datetime import date

from modules.scrapers.sites.institutional_temporal import resolve_institutional_publication


def test_filename_year_only_is_year_precision_not_day() -> None:
    result = resolve_institutional_publication(
        url="https://x.gov.br/docs/Relatorio_2023.pdf",
        hit_published="",
        since_date=date(2023, 1, 1),
        until_date=date(2023, 12, 31),
    )
    assert result.precision == "year"
    assert result.publication_iso is None
    assert result.reference_year == 2023


def test_url_embedded_full_date_is_day_precision() -> None:
    result = resolve_institutional_publication(
        url="https://news.example/2024/05/12/item.pdf",
        hit_published="",
        since_date=date(2024, 5, 1),
        until_date=date(2024, 5, 31),
    )
    assert result.precision == "day"
    assert result.publication_iso == "2024-05-12"


def test_report_2023_in_window_2024_publication_unknown() -> None:
    result = resolve_institutional_publication(
        url="https://x.gov.br/incidentes_2023.pdf",
        hit_published="",
        since_date=date(2024, 1, 1),
        until_date=date(2024, 12, 31),
    )
    assert result.precision == "year"
    assert result.in_analysis_window is False


def test_hit_published_day_used() -> None:
    result = resolve_institutional_publication(
        url="https://x.gov.br/file.pdf",
        hit_published="2024-03-15",
        since_date=date(2024, 3, 1),
        until_date=date(2024, 3, 31),
    )
    assert result.precision == "day"
    assert result.publication_iso == "2024-03-15"