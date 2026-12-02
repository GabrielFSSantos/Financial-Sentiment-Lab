from pathlib import Path

from modules.scrapers import PROJECT_ROOT
from modules.scrapers.benchmark.editorial import compare_fixture_html, pick_recommended

SELECTORS = [("body", ".mc-article-body p"), ("article_p", "article p")]


def test_exame_fixture_prefers_body_selector() -> None:
    path = PROJECT_ROOT / "tests/fixtures/exame_article.html"
    cands = compare_fixture_html(path, SELECTORS)
    assert pick_recommended(cands) == "body"


def test_all_portal_fixtures_present() -> None:
    names = [
        "valor_article.html",
        "g1_article.html",
        "infomoney_article.html",
        "money_times_article.html",
        "exame_article.html",
    ]
    base = Path(PROJECT_ROOT) / "tests/fixtures"
    assert all((base / n).is_file() for n in names)