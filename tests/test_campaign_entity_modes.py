"""Cenários de campanha / entidades (exec.md §4)."""

from pathlib import Path

import yaml

from modules.scrapers.schema.entities import runtime_from_config_path


def test_sabesp_only_campaign() -> None:
    rt = runtime_from_config_path(Path("configs/entities.yaml"))
    matches = rt.match_entities("Sabesp anuncia tarifa")
    assert len(matches) == 1 and matches[0].ticker == "SBSP3"
    m = rt.match_entity("Ação SBSP3 da Sabesp")
    assert m is not None
    assert m.ticker == "SBSP3"


def test_multi_company_campaign() -> None:
    rt = runtime_from_config_path(Path("configs/entities.yaml"))
    matches = rt.match_entities("Sabesp e Copasa discutem saneamento; SAPR4 estável.")
    tickers = {m.ticker for m in matches}
    assert tickers >= {"SBSP3", "CSMG3", "SAPR4"}


def test_synthetic_sector_no_auto_sabesp() -> None:
    body = {
        "schema_version": "1.0",
        "sector_keywords": ["energia", "petróleo"],
        "entities": [
            {"company": "Petrobras", "sector": "Energia", "ticker": "PETR4"},
        ],
        "name_aliases": [],
        "ticker_aliases": {"PETR4": {"company": "Petrobras", "sector": "Energia", "ticker": "PETR4"}},
    }
    from modules.scrapers.schema.entities import EntityRuntime, runtime_from_config_path

    path = Path("tests/fixtures/entities_petro.yaml")
    path.write_text(yaml.safe_dump(body), encoding="utf-8")
    rt = runtime_from_config_path(path)
    assert rt.match_entity("Setor de saneamento avança") is None
    assert rt.match_entity("Petrobras PETR4 lucro") is not None


def test_no_entity_no_sector_keyword() -> None:
    rt = runtime_from_config_path(Path("configs/entities.yaml"))
    assert rt.match_entity("Bolsa fecha em alta sem menções ao setor") is None