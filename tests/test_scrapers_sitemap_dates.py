from datetime import date

from modules.scrapers.core.search import SearchHit, _date_from_article_url


def test_ab_noticia_date_with_day():
    url = "https://agenciabrasil.ebc.com.br/economia/noticia/2024-07/18/slug"
    assert _date_from_article_url(url) == date(2024, 7, 18)


def test_globo_style_date():
    url = "https://valor.globo.com/x/noticia/2023/11/29/foo.ghtml"
    assert _date_from_article_url(url) == date(2023, 11, 29)


def test_ab_noticia_year_month_fallback():
    url = "https://agenciabrasil.ebc.com.br/geral/noticia/2016-03/slug"
    assert _date_from_article_url(url) == date(2016, 3, 1)


def test_sabesp_slug_date():
    url = (
        "https://www.sabesp.com.br/a-sabesp/central-noticias/noticias/"
        "exemplo-sabesp-agua-25-11-2026"
    )
    assert _date_from_article_url(url) == date(2026, 11, 25)