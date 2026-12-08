"""Sidecar JSONL de metadados documentais (fora do CSV histórico)."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any, Mapping


def default_sidecar_path(
    *,
    campaign: str,
    site_key: str,
    run_id: str | None = None,
) -> Path:
    from modules.scrapers import PROJECT_ROOT

    if run_id:
        return (
            PROJECT_ROOT
            / "outputs"
            / "campaigns"
            / campaign
            / "scrape"
            / "meta"
            / "runs"
            / run_id
            / f"{site_key}_document_meta.jsonl"
        )
    return (
        PROJECT_ROOT
        / "outputs"
        / "campaigns"
        / campaign
        / "scrape"
        / "meta"
        / f"{site_key}_document_meta.jsonl"
    )


def resolve_sidecar_path(
    *,
    campaign: str,
    site_key: str,
    scraping: Mapping[str, Any],
    defaults: Mapping[str, Any] | None = None,
) -> Path:
    run_id = str(
        scraping.get("run_id")
        or scraping.get("campaign_run_id")
        or (defaults or {}).get("campaign_run_id")
        or ""
    ).strip()
    return default_sidecar_path(
        campaign=campaign,
        site_key=site_key,
        run_id=run_id or None,
    )


def _read_sidecar_rows(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows


def _write_sidecar_atomic(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".meta_", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            for row in rows:
                handle.write(json.dumps(row, ensure_ascii=False) + "\n")
        os.replace(tmp_name, path)
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)


def upsert_document_meta(
    path: Path,
    record_id: str,
    meta: Mapping[str, Any],
    *,
    run_id: str | None = None,
    cell_since: str | None = None,
    cell_until: str | None = None,
) -> None:
    """Substitui linha por ``record_id``; mantém ordem das demais."""
    payload = {"record_id": record_id, **dict(meta)}
    if run_id:
        payload["run_id"] = run_id
    if cell_since:
        payload["cell_since"] = cell_since
    if cell_until:
        payload["cell_until"] = cell_until
    rows = _read_sidecar_rows(path)
    replaced = False
    out: list[dict[str, Any]] = []
    for row in rows:
        if str(row.get("record_id") or "") == record_id:
            out.append(payload)
            replaced = True
        else:
            out.append(row)
    if not replaced:
        out.append(payload)
    _write_sidecar_atomic(path, out)


def append_document_meta(
    path: Path,
    record_id: str,
    meta: Mapping[str, Any],
    *,
    run_id: str | None = None,
    cell_since: str | None = None,
    cell_until: str | None = None,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"record_id": record_id, **dict(meta)}
    if run_id:
        payload["run_id"] = run_id
    if cell_since:
        payload["cell_since"] = cell_since
    if cell_until:
        payload["cell_until"] = cell_until
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(payload, ensure_ascii=False) + "\n")