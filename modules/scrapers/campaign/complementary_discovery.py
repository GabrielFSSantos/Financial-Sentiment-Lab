"""Manifesto e validação — descoberta complementar (índices públicos autorizados)."""

from __future__ import annotations

import re
from collections import defaultdict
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
_CAMPAIGN_PLAN_START = date(2022, 5, 2)
_QUARTER_JOB_RE = re.compile(r"::(\d{4})-Q([1-4])::")
_BACKLOG_JOB_FULL_RE = re.compile(
    r"^(?P<source>[a-z0-9_]+)::(?P<year>\d{4})-Q(?P<quarter>[1-4])::full_recollection_b11$"
)
_DIAGNOSTIC_FETCH_MODE = "diagnostic_fetch"
_CONFLICTING_PUBLICATION_DATE_RE = re.compile(
    r"publicad[oa]?\s+em\s+(\d{1,2})/(\d{1,2})/(\d{4})",
    re.IGNORECASE,
)
_ESTIMATED_LIMITATION_RE = re.compile(
    r"estimad|hipótese|hipotese|requer conferência|requer conferencia|"
    r"não comprov|nao comprov|publicação estimada|publicacao estimada|apenas índice|apenas indice",
    re.IGNORECASE,
)
_ALLOWED_DOMAINS: dict[str, frozenset[str]] = {
    "agencia_brasil": frozenset({"agenciabrasil.ebc.com.br", "agenciabrasil.ebc.com.br."}),
    "cetesb": frozenset(
        {
            "cetesb.sp.gov.br",
            "www.cetesb.sp.gov.br",
            "autenticidade.cetesb.sp.gov.br",
            "repositorio.cetesb.sp.gov.br",
        }
    ),
    "mp_sp": frozenset({"mpsp.mp.br", "www.mpsp.mp.br", "portal.mpsp.mp.br"}),
    "arsesp": frozenset({"arsesp.sp.gov.br", "www.arsesp.sp.gov.br"}),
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


def manifest_is_diagnostic_only(doc: Mapping[str, Any]) -> bool:
    policy = str(doc.get("execution_policy") or "").strip().lower()
    if policy in {"diagnostic_only", "diagnosis_only", "documented_diagnosis_only"}:
        return True
    if str(doc.get("provider") or "").strip() == "documented_diagnosis_only":
        return True
    blob = " ".join(str(x) for x in (doc.get("limitations") or []))
    lowered = blob.lower()
    if "não autoriza fetch" in lowered or "nao autoriza fetch" in lowered:
        if "diagnóstico" in lowered or "diagnostico" in lowered:
            return True
    if policy == "diagnostic_only":
        return True
    return False


def publication_limitations_suggest_estimate(*parts: str) -> bool:
    text = " ".join(p for p in parts if p).strip()
    if not text:
        return False
    return bool(_ESTIMATED_LIMITATION_RE.search(text))


def _quarter_date_bounds(year: int, quarter: int) -> tuple[date, date]:
    starts = {1: (1, 1), 2: (4, 1), 3: (7, 1), 4: (10, 1)}
    ends = {1: (3, 31), 2: (6, 30), 3: (9, 30), 4: (12, 31)}
    sm, sd = starts[quarter]
    em, ed = ends[quarter]
    since = date(year, sm, sd)
    until = date(year, em, ed)
    if since < _CAMPAIGN_PLAN_START and year == 2022 and quarter == 2:
        since = _CAMPAIGN_PLAN_START
    return since, until


def backlog_job_quarter_window(job_id: str) -> tuple[date, date] | None:
    m = _QUARTER_JOB_RE.search(str(job_id or ""))
    if not m:
        return None
    return _quarter_date_bounds(int(m.group(1)), int(m.group(2)))


def complementary_entry_recovery_mode(entry: Mapping[str, Any], doc: Mapping[str, Any]) -> str:
    return str(entry.get("recovery_mode") or doc.get("recovery_mode") or "").strip().lower()


def entry_is_diagnostic_fetch(entry: Mapping[str, Any], doc: Mapping[str, Any]) -> bool:
    return complementary_entry_recovery_mode(entry, doc) == _DIAGNOSTIC_FETCH_MODE


def _date_quarter(d: date) -> tuple[int, int]:
    return d.year, (d.month - 1) // 3 + 1


def manifest_window_single_quarter(since_d: date, until_d: date) -> tuple[int, int] | None:
    q0 = _date_quarter(since_d)
    q1 = _date_quarter(until_d)
    if q0 != q1:
        return None
    return q0


def validate_effective_backlog_job_id(doc: Mapping[str, Any], job_id: str) -> str | None:
    """Valida job efetivo (manifesto ou override CLI) contra fonte, rodada e janela."""
    jid = str(job_id or "").strip()
    if not jid:
        return None
    m = _BACKLOG_JOB_FULL_RE.match(jid)
    if not m:
        return "backlog_job_id_malformed"
    source = str(doc.get("source") or "").strip()
    if m.group("source") != source:
        return "backlog_job_source_mismatch"
    since_d = _parse_iso_date(str(doc.get("since") or ""))
    until_d = _parse_iso_date(str(doc.get("until") or ""))
    if since_d is None or until_d is None:
        return "window_invalid"
    manifest_q = manifest_window_single_quarter(since_d, until_d)
    if manifest_q is None:
        return "manifest_window_spans_quarters"
    job_q = (int(m.group("year")), int(m.group("quarter")))
    if manifest_q != job_q:
        return "backlog_job_quarter_mismatch_manifest_window"
    job_window = backlog_job_quarter_window(jid)
    if job_window is None:
        return "backlog_job_quarter_unresolved"
    jq0, jq1 = job_window
    if since_d < jq0 or until_d > jq1:
        return "manifest_window_outside_backlog_job_quarter"
    if since_d < _CAMPAIGN_PLAN_START:
        return "manifest_window_before_campaign_plan"
    if until_d > _OPERATIONAL_UNTIL:
        return "window_beyond_operational_cutoff"
    return None


def publication_limitations_conflict_with_date_iso(ev: Any) -> bool:
    """Detecta data explícita em limitations divergente de date_iso (defesa editorial)."""
    from modules.scrapers.schema.complementary_evidence import ComplementaryIndexEvidence

    if not isinstance(ev, ComplementaryIndexEvidence):
        return False
    lim = str(ev.limitations or "")
    if not lim:
        return False
    m = _CONFLICTING_PUBLICATION_DATE_RE.search(lim)
    if not m:
        return False
    day, month, year = int(m.group(1)), int(m.group(2)), int(m.group(3))
    try:
        alt = date(year, month, day)
    except ValueError:
        return False
    pub = _parse_iso_date(ev.date_iso)
    return pub is not None and alt != pub


def _entry_dict(item: Any, doc: Mapping[str, Any]) -> dict[str, Any] | None:
    if isinstance(item, str):
        return {"url": item.strip(), "query": doc.get("query")}
    if isinstance(item, dict):
        row = dict(item)
        row.setdefault("query", doc.get("query"))
        return row
    return None


def validate_complementary_manifest_for_execution(
    doc: Mapping[str, Any],
    *,
    allow_diagnostic: bool = False,
    backlog_job_id: str | None = None,
) -> str | None:
    """Validação pré-execução: janela, evidência temporal e política diagnóstica."""
    err = validate_complementary_manifest(doc)
    if err:
        return err
    effective_job = str(backlog_job_id if backlog_job_id is not None else doc.get("backlog_job_id") or "").strip()
    if effective_job:
        job_err = validate_effective_backlog_job_id(doc, effective_job)
        if job_err:
            return job_err
    if manifest_is_diagnostic_only(doc):
        if allow_diagnostic:
            return None
        return "manifest_diagnostic_only_not_executable"
    urls = doc.get("discovered_urls") or []
    if not urls:
        return "discovered_urls_empty_for_execution"
    since_d = _parse_iso_date(str(doc.get("since") or ""))
    until_d = _parse_iso_date(str(doc.get("until") or ""))
    if since_d is None or until_d is None:
        return "window_invalid"
    if since_d < _CAMPAIGN_PLAN_START:
        return "manifest_window_before_campaign_plan"
    if until_d > _OPERATIONAL_UNTIL:
        return "window_beyond_operational_cutoff"
    job_window = backlog_job_quarter_window(effective_job)
    from modules.scrapers.schema.complementary_evidence import (
        NON_PUBLICATION_DATE_KINDS,
        complementary_index_evidence_from_entry,
    )

    for idx, item in enumerate(urls):
        entry = _entry_dict(item, doc)
        if entry is None:
            return f"url_entry_invalid_at_{idx}"
        mode = str(entry.get("recovery_mode") or doc.get("recovery_mode") or "").strip().lower()
        if mode == "diagnostic_fetch":
            continue
        ev = complementary_index_evidence_from_entry(entry)
        block = entry.get("publication_evidence")
        lim_parts = []
        if isinstance(block, dict):
            lim_parts.append(str(block.get("limitations") or ""))
        lim_parts.append(str(entry.get("limitations") or ""))
        if ev and ev.limitations:
            lim_parts.append(ev.limitations)
        if publication_limitations_suggest_estimate(*lim_parts):
            if ev and ev.transports_publication_day():
                return f"estimated_publication_not_executable_at_{idx}"
        if ev is None:
            return f"publication_evidence_missing_at_{idx}"
        kind = (ev.date_kind or "unknown_date").strip()
        if kind in NON_PUBLICATION_DATE_KINDS and kind != "unknown_date":
            return f"non_publication_date_kind_at_{idx}"
        if not ev.transports_publication_day():
            return f"publication_evidence_insufficient_at_{idx}"
        if publication_limitations_conflict_with_date_iso(ev):
            return f"publication_limitations_conflict_at_{idx}"
        pub_d = _parse_iso_date(ev.date_iso)
        if pub_d is None:
            return f"publication_date_invalid_at_{idx}"
        if pub_d > _OPERATIONAL_UNTIL:
            return f"publication_beyond_operational_cutoff_at_{idx}"
        if pub_d < _CAMPAIGN_PLAN_START:
            return f"publication_before_campaign_plan_at_{idx}"
        if not (since_d <= pub_d <= until_d):
            return f"publication_outside_manifest_window_at_{idx}"
        if job_window is not None:
            jq0, jq1 = job_window
            if not (jq0 <= pub_d <= jq1):
                return f"publication_incompatible_with_backlog_job_at_{idx}"
    return None


_KNOWN_CORRECTION_POLICIES = frozenset(
    {
        "",
        "publication_date_primary_page_b36",
    }
)


def resolve_complementary_canonical_publication_date(
    *,
    entry: Mapping[str, Any],
    record: Mapping[str, Any],
    manifest: Mapping[str, Any],
) -> tuple[str | None, dict[str, Any], str | None]:
    """Política única de data canônica — adapter observado; manifesto não sobrescreve."""
    meta: dict[str, Any] = {}
    policy = str(manifest.get("correction_policy") or "").strip()
    if policy and policy not in _KNOWN_CORRECTION_POLICIES:
        return None, meta, "correction_policy_unrecognized"
    adapter_raw = str(record.get("data") or "").strip()[:10]
    adapter_d = _parse_iso_date(adapter_raw)
    if adapter_d is None:
        return None, meta, "adapter_publication_date_invalid"
    meta["adapter_date_iso"] = adapter_raw
    meta["canonical_date_iso"] = adapter_raw
    meta["canonical_date_source"] = "adapter_observed"
    if policy == "publication_date_primary_page_b36":
        meta["correction_policy_note"] = policy
    from modules.scrapers.schema.complementary_evidence import complementary_index_evidence_from_entry

    ev = complementary_index_evidence_from_entry(dict(entry))
    manifest_pub = _parse_iso_date(ev.date_iso) if ev else None
    if manifest_pub is not None and manifest_pub != adapter_d:
        meta["manifest_date_iso"] = ev.date_iso if ev else None
        meta["date_resolution"] = "primary_page_over_manifest_hypothesis"
    return adapter_raw, meta, None


def validate_recovered_complementary_row(
    *,
    entry: Mapping[str, Any],
    record: Mapping[str, Any] | None,
    manifest: Mapping[str, Any],
    since_d: date,
    until_d: date,
    backlog_job_id: str | None = None,
) -> tuple[str | None, dict[str, Any]]:
    """Validação pós-fetch da data pública antes de materializar elegível."""
    meta: dict[str, Any] = {}
    if not record:
        return "post_fetch_record_missing", meta
    canonical_raw, resolve_meta, resolve_err = resolve_complementary_canonical_publication_date(
        entry=entry,
        record=record,
        manifest=manifest,
    )
    meta.update(resolve_meta)
    if resolve_err:
        return f"post_fetch_{resolve_err}", meta
    pub_d = _parse_iso_date(str(canonical_raw or ""))
    if pub_d is None:
        return "post_fetch_publication_date_invalid", meta
    meta["observed_date_iso"] = str(canonical_raw)
    if pub_d < _CAMPAIGN_PLAN_START:
        return "post_fetch_publication_before_campaign_plan", meta
    if pub_d > _OPERATIONAL_UNTIL:
        return "post_fetch_publication_beyond_operational_cutoff", meta
    if not (since_d <= pub_d <= until_d):
        return "post_fetch_publication_outside_manifest_window", meta
    job_window = backlog_job_quarter_window(backlog_job_id or "")
    if job_window is not None:
        jq0, jq1 = job_window
        if not (jq0 <= pub_d <= jq1):
            return "post_fetch_publication_incompatible_with_backlog_job", meta
    return None, meta


def _parse_row_publication_iso(row: Mapping[str, Any]) -> str:
    return str(row.get("data") or "").strip()[:10]


def complementary_matrix_entries_from_rows(
    *,
    site_key: str,
    rows: list[Mapping[str, Any]],
    index_window_since: str,
    index_window_until: str,
) -> list[dict[str, Any]]:
    """Uma célula mensal por documento elegível (data pública), sem replicar pelo intervalo do índice."""
    from modules.scrapers.campaign.time_windows import month_windows
    from datetime import date as date_cls

    since_d = date_cls.fromisoformat(index_window_since[:10])
    until_d = date_cls.fromisoformat(index_window_until[:10])
    counts: dict[tuple[str, str], int] = defaultdict(int)
    for row in rows:
        pub = _parse_row_publication_iso(row)
        if not pub or len(pub) < 10:
            continue
        try:
            pub_d = date_cls.fromisoformat(pub)
        except ValueError:
            continue
        for w_since, w_until in month_windows(since_d, until_d):
            if date_cls.fromisoformat(w_since) <= pub_d <= date_cls.fromisoformat(w_until):
                counts[(w_since, w_until)] += 1
                break
    entries: list[dict[str, Any]] = []
    for (w_since, w_until), added in sorted(counts.items()):
        entries.append(
            {
                "site": site_key,
                "since": w_since,
                "until": w_until,
                "coverage_status": "discovery_incomplete",
                "status": "ok",
                "added_rows": added,
                "modalidade": "complementary_discovery",
            }
        )
    return entries


def complementary_matrix_summary_payload(
    *,
    site_key: str,
    eligible_rows: list[Mapping[str, Any]],
    index_window_since: str,
    index_window_until: str,
    complementary_metrics: dict[str, Any],
) -> dict[str, Any]:
    from modules.scrapers.campaign.coverage_consolidation import summarize_operational_with_state

    entries = complementary_matrix_entries_from_rows(
        site_key=site_key,
        rows=eligible_rows,
        index_window_since=index_window_since,
        index_window_until=index_window_until,
    )
    cells_planned = len(entries)
    operational = summarize_operational_with_state(entries, cells_planned=cells_planned or 1)
    operational["modalidade"] = "complementary_discovery"
    operational["index_window_since"] = index_window_since[:10]
    operational["index_window_until"] = index_window_until[:10]
    return {
        "cells_planned": cells_planned or 1,
        "entries": entries,
        "operational": operational,
        "complementary_metrics": complementary_metrics,
    }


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


def search_hit_from_complementary_entry(entry: Mapping[str, Any]) -> "SearchHit":
    """Preserva título e hipótese de data do manifesto no SearchHit."""
    from modules.scrapers.core.search import SearchHit
    from modules.scrapers.schema.complementary_evidence import (
        complementary_index_evidence_from_entry,
    )

    url = str(entry.get("url") or "").strip()
    index_evidence = complementary_index_evidence_from_entry(entry)
    title = str(entry.get("observed_title") or entry.get("title") or "").strip()
    if index_evidence and index_evidence.title_observed and not title:
        title = index_evidence.title_observed
    published = ""
    if index_evidence and index_evidence.transports_publication_day():
        published = index_evidence.date_iso[:10]
    return SearchHit(url=url, title=title, published=published, index_evidence=index_evidence)