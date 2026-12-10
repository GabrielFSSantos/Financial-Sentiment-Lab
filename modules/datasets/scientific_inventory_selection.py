"""Seleção de documento canônico — mesmas regras do inventário de recoleta (B.41)."""

from __future__ import annotations

from typing import Any, Mapping

from modules.scrapers.recollection.inventory import (
    _document_merge_precedence,
    _successor_rank,
)


def inventory_row_precedence(row: Mapping[str, Any]) -> tuple[int, int, tuple[int, str]]:
    """Precedência estrutural + onda sucessora para linha reconciled do inventário."""
    entry = dict(row)
    entry["_run_rank"] = _successor_rank(str(row.get("run_id") or ""))
    return _document_merge_precedence(entry)


def select_canonical_inventory_rows(rows: list[Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
    """Agrega por ``record_id`` usando regras de sucessão do inventário (não first-wins)."""
    selected: dict[str, dict[str, Any]] = {}
    for row in rows:
        rid = str(row.get("record_id") or "").strip()
        if not rid:
            continue
        prev = selected.get(rid)
        if prev is None:
            selected[rid] = dict(row)
            continue
        if inventory_row_precedence(row) > inventory_row_precedence(prev):
            selected[rid] = dict(row)
    return selected