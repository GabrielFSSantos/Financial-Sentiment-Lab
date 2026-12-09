"""Manifesto e validação — descoberta complementar (índices públicos autorizados)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Mapping

SCHEMA_VERSION = "complementary_discovery_v1"
REQUIRED_TOP = (
    "schema_version",
    "campaign_id",
    "collection_round",
    "source",
    "discovery_mode",
    "provider",
    "queried_at",
    "since",
    "until",
)


def validate_complementary_manifest(doc: Mapping[str, Any]) -> str | None:
    if not doc:
        return "manifest_empty"
    if str(doc.get("schema_version") or "") != SCHEMA_VERSION:
        return "schema_version_mismatch"
    for key in REQUIRED_TOP:
        if not str(doc.get(key) or "").strip():
            return f"missing_{key}"
    if str(doc.get("discovery_mode") or "") != "complementary_discovery":
        return "discovery_mode_invalid"
    urls = doc.get("discovered_urls")
    if not isinstance(urls, list):
        return "discovered_urls_invalid"
    for idx, item in enumerate(urls):
        if isinstance(item, str):
            if not item.strip():
                return f"url_empty_at_{idx}"
            continue
        if not isinstance(item, dict):
            return f"url_entry_invalid_at_{idx}"
        if not str(item.get("url") or "").strip():
            return f"url_missing_at_{idx}"
    try:
        datetime.fromisoformat(str(doc.get("queried_at") or "").replace("Z", "+00:00"))
    except ValueError:
        return "queried_at_invalid"
    return None


def normalize_url_entries(doc: Mapping[str, Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for item in doc.get("discovered_urls") or []:
        if isinstance(item, str):
            out.append({"url": item.strip(), "query": doc.get("query")})
            continue
        if isinstance(item, dict):
            row = dict(item)
            row.setdefault("query", doc.get("query"))
            out.append(row)
    return out