"""Sidecar JSONL de metadados documentais (fora do CSV histórico)."""

from __future__ import annotations

import json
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