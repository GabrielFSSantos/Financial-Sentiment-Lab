from pathlib import Path

from modules.scrapers.schema.entity_relations import relations_for_record, upsert_entity_relations


def test_upsert_idempotent(tmp_path: Path) -> None:
    path = tmp_path / "g1_entities.jsonl"
    record = {
        "id": "g1_x",
        "titulo": "Sabesp SBSP3",
        "noticia": "Corpo sobre a Sabesp.",
        "url": "https://example.com/a",
        "fonte": "G1",
    }
    assert upsert_entity_relations(path, [record], defaults=None) == 1
    assert upsert_entity_relations(path, [record], defaults=None) == 0
    assert path.read_text(encoding="utf-8").count("\n") == 1


def test_upsert_revision_updates(tmp_path: Path) -> None:
    path = tmp_path / "g1_entities.jsonl"
    base = {
        "id": "g1_x",
        "titulo": "T",
        "noticia": "v1",
        "url": "https://example.com/a",
        "fonte": "G1",
    }
    upsert_entity_relations(path, [base], defaults=None)
    changed = dict(base)
    changed["noticia"] = "v2 com Copasa e Sanepar"
    n = upsert_entity_relations(path, [changed], defaults=None)
    assert n == 1
    rel = relations_for_record(changed, defaults=None)
    assert len(rel["entities"]) >= 1