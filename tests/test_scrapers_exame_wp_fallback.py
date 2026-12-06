from unittest.mock import patch

from modules.scrapers.core.search import SearchHit
from modules.scrapers.config.loader import load_scrapers_configuration
from modules.scrapers.sites.exame import ExameScraper


def test_exame_wp_api_fallback_builds_record(project_root):
    configuration = load_scrapers_configuration(
        project_root=project_root,
        config_path=project_root / "configs/scrapers_expansion.yaml",
    )
    site = next(s for s in configuration.sites if s.key == "exame")
    scraper = ExameScraper(configuration, site)
    body = (
        "A Sabesp anunciou investimentos em saneamento na grande São Paulo, com foco "
        "em redes de distribuição, qualidade da água potável e expansão de atendimento "
        "em municípios da região metropolitana. A companhia informou que as obras devem "
        "começar ainda no próximo trimestre, com recursos previstos no plano de "
        "investimentos apresentado aos acionistas na assembleia geral."
    )
    api_payload = (
        '[{"slug":"foo-sabesp-bar","link":"https://exame.com/brasil/foo-sabesp-bar/",'
        '"date":"2024-06-01T10:00:00","title":{"rendered":"Sabesp detalha plano"},'
        '"content":{"rendered":"<p>' + body + "</p>\"}}]"
    )

    def fake_fetch(url, timeout=30, headers=None):
        if "wp-json" in url:
            return api_payload
        raise OSError("blocked")

    with patch("modules.scrapers.sites.exame.fetch_text", side_effect=fake_fetch), patch(
        "modules.scrapers.sites.base.fetch_text", side_effect=fake_fetch
    ):
        record, miss = scraper._fetch_article(
            SearchHit(
                url="https://exame.com/brasil/foo-sabesp-bar/",
                title="Sabesp detalha plano de investimentos em saneamento",
                published="2024-06-01",
            ),
            since_date=__import__("datetime").date(2024, 1, 1),
            until_date=__import__("datetime").date(2024, 12, 31),
            timeout=10,
            delay=0,
            min_chars=40,
            seen_urls=set(),
            state=None,
            collection_mode="strict",
        )
    assert record is not None
    assert miss == "ok"
    assert "Sabesp" in record["noticia"]