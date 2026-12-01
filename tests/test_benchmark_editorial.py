from pathlib import Path

from modules.scrapers.benchmark.editorial import compare_fixture_html, pick_recommended


def test_valor_fixture_prefers_body_not_title_only() -> None:
    path = Path("tests/fixtures/valor_article.html")
    candidates = compare_fixture_html(
        path,
        [
            ("valor_mc", ".content-text__container p"),
            ("article_p", "article p"),
        ],
    )
    rec = pick_recommended(candidates)
    assert rec is not None
    chosen = next(c for c in candidates if c.label == rec)
    assert not chosen.title_eq_body or chosen.body_len > 80