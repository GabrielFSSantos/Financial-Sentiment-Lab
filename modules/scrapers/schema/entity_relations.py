"""Relações notícia–entidade (lado a lado ao CSV; uma linha por documento)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Mapping

from modules.scrapers.schema.csv import dedupe_key, read_csv
from modules.scrapers.schema.entities import resolve_entity_runtime


def _content_sha256(record: Mapping[str, str]) -> str:
    payload = f"{record.get('titulo', '')}\n{record.get('noticia', '')}".encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def relations_for_record(
    record: Mapping[str, str],
    *,
    defaults: Mapping[str, Any] | None,
) -> dict[str, Any]:
    runtime = resolve_entity_runtime(defaults)
    combined = f"{record.get('titulo', '')} {record.get('noticia', '')}".strip()
    matches = runtime.match_entities(combined)
    doc_id = str(record.get("id") or "").strip() or dedupe_key(record)
    return {
        "id": doc_id,
        "url": record.get("url", ""),
        "fonte": record.get("fonte", ""),
        "content_sha256": _content_sha256(record),
        "primary_ticker": matches[0].ticker if matches else "",
        "primary_company": matches[0].company if matches else "",
        "entities": [
            {"company": m.company, "sector": m.sector, "ticker": m.ticker}
            for m in matches
        ],
    }


def _load_index(path: Path) -> dict[str, dict[str, Any]]:
    if not path.is_file():
        return {}
    index: dict[str, dict[str, Any]] = {}
    with path.open(encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                payload = json.loads(line)
            except json.JSONDecodeError:
                continue
            doc_id = str(payload.get("id", "")).strip()
            if doc_id:
                index[doc_id] = payload
    return index


def upsert_entity_relations(
    path: Path,
    records: list[dict[str, str]],
    *,
    defaults: Mapping[str, Any] | None,
) -> int:
    """Atualiza JSONL por id; ignora regravação idêntica (idempotente)."""
    index = _load_index(path)
    changed = 0
    for record in records:
        rel = relations_for_record(record, defaults=defaults)
        doc_id = rel["id"]
        if not doc_id:
            continue
        prev = index.get(doc_id)
        if prev and prev.get("content_sha256") == rel["content_sha256"]:
            continue
        index[doc_id] = rel
        changed += 1
    if not changed and not records:
        return 0
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        for doc_id in sorted(index):
            fh.write(json.dumps(index[doc_id], ensure_ascii=False) + "\n")
    return changed


def correlate_persisted_records(
    csv_path: Path,
    batch: list[dict[str, str]],
) -> list[dict[str, str]]:
    """Somente linhas efetivamente presentes no CSV após append (fonte de verdade)."""
    if not batch:
        return []
    by_key = {dedupe_key(row): row for row in read_csv(csv_path) if dedupe_key(row)}
    out: list[dict[str, str]] = []
    seen: set[str] = set()
    for record in batch:
        key = dedupe_key(record)
        if not key or key in seen:
            continue
        stored = by_key.get(key)
        if stored is None:
            continue
        seen.add(key)
        out.append(dict(stored))
    return out


def new_records_for_csv(
    csv_path: Path,
    records: list[dict[str, str]],
) -> list[dict[str, str]]:
    existing = read_csv(csv_path)
    seen = {dedupe_key(r) for r in existing if dedupe_key(r)}
    out: list[dict[str, str]] = []
    for record in records:
        key = dedupe_key(record)
        if not key or key in seen:
            continue
        seen.add(key)
        out.append(record)
    return out


def append_entity_relations(
    path: Path,
    records: list[dict[str, str]],
    *,
    defaults: Mapping[str, Any] | None,
) -> int:
    return upsert_entity_relations(path, records, defaults=defaults)