from pathlib import Path

import yaml

from modules.scrapers.config.loader import load_scrapers_configuration
from modules.scrapers.pipeline.runner import run_scrape


def test_run_scrape_persists_csv_and_entity_relations(tmp_path: Path, monkeypatch) -> None:
    cfg_yaml = tmp_path / "scrapers.yaml"
    cfg_yaml.write_text(
        yaml.safe_dump(
            {
                "defaults": {"raw_dir": "raw", "collection_mode": "strict"},
                "sites": {
                    "stub": {
                        "enabled": True,
                        "display_name": "Stub",
                        "adapter": "modules.scrapers.sites.base.SiteScraper",
                        "output_file": "stub.csv",
                        "scraping": {},
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    (tmp_path / "raw").mkdir()
    record = {
        "id": "stub_abc",
        "data": "2022-01-01",
        "empresa": "Sabesp",
        "setor": "Saneamento",
        "ticker": "SBSP3",
        "titulo": "Título teste",
        "noticia": "Corpo com menção à Sabesp.",
        "fonte": "stub",
        "url": "https://example.com/noticia-stub",
    }

    def fake_scrape(self, **_kwargs):
        return [dict(record)]

    monkeypatch.setattr(
        "modules.scrapers.sites.base.SiteScraper.scrape",
        fake_scrape,
    )
    configuration = load_scrapers_configuration(project_root=tmp_path, config_path=cfg_yaml)
    added = run_scrape(configuration, since="2022-01-01", until="2022-01-31", site_key="stub")
    assert added == 1
    csv_path = tmp_path / "raw" / "stub.csv"
    rel_path = tmp_path / "raw" / "stub_entities.jsonl"
    assert csv_path.is_file()
    assert rel_path.is_file()
    assert "stub_abc" in rel_path.read_text(encoding="utf-8")
    added_again = run_scrape(configuration, since="2022-01-01", until="2022-01-31", site_key="stub")
    assert added_again == 0
    assert rel_path.read_text(encoding="utf-8").count("stub_abc") == 1