"""Manifesto e validação — descoberta complementar (índices públicos autorizados)."""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Any, Mapping
from urllib.parse import urlparse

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
_EXPECTED_CAMPAIGN = "sabesp_expansao_2026"
_EXPECTED_ROUND = "full_recollection_b11"
_OPERATIONAL_UNTIL = date(2026, 12, 7)
_ALLOWED_DOMAINS: dict[str, frozenset[str]] = {
    "agencia_brasil": frozenset({"agenciabrasil.ebc.com.br", "agenciabrasil.ebc.com.br."}),
    "cetesb": frozenset({"cetesb.sp.gov.br", "www.cetesb.sp.gov.br"}),
    "mp_sp": frozenset({"mpsp.mp.br", "www.mpsp.mp.br", "portal.mpsp.mp.br"}),
}
_RUN_ID_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_.:-]{0,120}$")


def _parse_iso_date(value: str) -> date | None:
    text = str(value or "").strip()[:10]
    if len(text) < 10:
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def _domain_allowed(source: str, url: str) -> bool:
    allowed = _ALLOWED_DOMAINS.get(source)
    if not allowed:
        return False
    host = (urlparse(url).hostname or "").lower().rstrip(".")
    return host in {d.rstrip(".") for d in allowed}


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
    if str(doc.get("campaign_id") or "").strip() != _EXPECTED_CAMPAIGN:
        return "campaign_id_mismatch"
    if str(doc.get("collection_round") or "").strip() != _EXPECTED_ROUND:
        return "collection_round_mismatch"
    source = str(doc.get("source") or "").strip()
    if source not in _ALLOWED_DOMAINS:
        return "source_not_registered"
    since_d = _parse_iso_date(str(doc.get("since") or ""))
    until_d = _parse_iso_date(str(doc.get("until") or ""))
    if since_d is None or until_d is None:
        return "window_invalid"
    if since_d > until_d:
        return "window_inverted"
    if until_d > _OPERATIONAL_UNTIL:
        return "window_beyond_operational_cutoff"
    try:
        queried = datetime.fromisoformat(str(doc.get("queried_at") or "").replace("Z", "+00:00"))
    except ValueError:
        return "queried_at_invalid"
    if queried.tzinfo is None:
        return "queried_at_not_timezone_aware"
    provider = str(doc.get("provider") or "").strip()
    if len(provider) < 3:
        return "provider_invalid"
    query = doc.get("query")
    if query is not None and not str(query).strip():
        return "query_empty"
    urls = doc.get("discovered_urls")
    if not isinstance(urls, list):
        return "discovered_urls_invalid"
    seen: set[str] = set()
    for idx, item in enumerate(urls):
        raw_url = ""
        if isinstance(item, str):
            raw_url = item.strip()
        elif isinstance(item, dict):
            raw_url = str(item.get("url") or "").strip()
        else:
            return f"url_entry_invalid_at_{idx}"
        if not raw_url:
            return f"url_missing_at_{idx}"
        parsed = urlparse(raw_url)
        if parsed.scheme not in {"http", "https"}:
            return f"url_scheme_invalid_at_{idx}"
        if not parsed.netloc or parsed.hostname in {"localhost", "127.0.0.1"}:
            return f"url_host_invalid_at_{idx}"
        if not _domain_allowed(source, raw_url):
            return f"url_domain_not_allowed_at_{idx}"
        norm = raw_url.split("#", 1)[0]
        if norm in seen:
            return f"url_duplicate_at_{idx}"
        seen.add(norm)
    backlog_job = doc.get("backlog_job_id")
    if backlog_job is not None and not str(backlog_job).strip():
        return "backlog_job_id_empty"
    return None


def validate_complementary_run_id(run_id: str, *, manifest: Mapping[str, Any]) -> str | None:
    rid = str(run_id or "").strip()
    if not rid or not _RUN_ID_RE.match(rid):
        return "run_id_invalid"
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