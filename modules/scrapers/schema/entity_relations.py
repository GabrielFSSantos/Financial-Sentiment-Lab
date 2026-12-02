"""Relações notícia–entidade (lado a lado ao CSV; uma linha por documento)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping

from modules.scrapers.schema.csv import dedupe_key
from modules.scrapers.schema.entities import EntityMatch, resolve_entity_runtime


def relations_for_record(
    record: Mapping[str, str],
    *,
    defaults: Mapping[str, Any] | None,
) -> dict[str, Any]:
    runtime = resolve_entity_runtime(defaults)
    combined = f"{record.get('titulo', '')} {record.get('noticia', '')}".strip()
    matches = runtime.match_entities(combined)
    doc_id = record.get("id") or dedupe_key(record)
    return {
        "id": doc_id,
        "url": record.get("url", ""),
        "fonte": record.get("fonte", ""),
        "primary_ticker": matches[0].ticker if matches else "",
        "primary_company": matches[0].company if matches else "",
        "entities": [
            {"company": m.company, "sector": m.sector, "ticker": m.ticker}
            for m in matches
        ],
    }


def append_entity_relations(
    path: Path,
    records: list[dict[str, str]],
    *,
    defaults: Mapping[str, Any] | None,
) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    written = 0
    with path.open("a", encoding="utf-8") as fh:
        for record in records:
            payload = relations_for_record(record, defaults=defaults)
            fh.write(json.dumps(payload, ensure_ascii=False) + "\n")
            written += 1
    return written