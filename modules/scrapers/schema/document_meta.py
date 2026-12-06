"""Sidecar JSONL de metadados documentais (fora do CSV histórico)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping


def default_sidecar_path(*, campaign: str, site_key: str) -> Path:
    from modules.scrapers import PROJECT_ROOT

    return (
        PROJECT_ROOT
        / "outputs"
        / "campaigns"
        / campaign
        / "scrape"
        / "meta"
        / f"{site_key}_document_meta.jsonl"
    )


def append_document_meta(path: Path, record_id: str, meta: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"record_id": record_id, **dict(meta)}
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(payload, ensure_ascii=False) + "\n")