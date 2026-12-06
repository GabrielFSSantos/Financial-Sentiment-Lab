"""Sitemap: lastmod não exclui URL sem data embutida."""

from datetime import date

from modules.scrapers.core.search import _link_in_date_window


def test_link_without_url_date_stays_in_window() -> None:
    link = "https://agenciabrasil.ebc.com.br/economia/noticia/2022/01/foo"
    assert _link_in_date_window(
        link,
        since_date=date(2022, 1, 1),
        until_date=date(2022, 12, 31),
    )