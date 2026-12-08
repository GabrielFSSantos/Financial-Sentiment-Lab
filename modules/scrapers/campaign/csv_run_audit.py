"""Auditoria de CSV de run de scrape (contagens lógicas, não linhas físicas)."""

from __future__ import annotations

import hashlib
import re
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Any

from modules.scrapers.schema.csv import CORPUS_COLUMNS, dedupe_key, normalize_url, read_csv

_REQUIRED = frozenset(CORPUS_COLUMNS)


def _physical_line_count(path: Path) -> int:
    n = 0
    with path.open("rb") as handle:
        for line in handle:
            if line.strip():
                n += 1
    return n


def _text_sha(body: str) -> str:
    return hashlib.sha256((body or "").encode("utf-8")).hexdigest()


def _parse_date(raw: str) -> date | None:
    text = (raw or "").strip()[:10]
    if len(text) < 10:
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def csv_basename_for_source(source: str) -> str:
    if source == "g1_economia":
        return "g1.csv"
    return f"{source}.csv"


def resolve_run_csv(*, campaign_id: str, run_id: str, source: str) -> Path:
    from modules.scrapers import PROJECT_ROOT

    name = csv_basename_for_source(source)
    return PROJECT_ROOT / f"data/campaigns/{campaign_id}/scrapers/runs/{run_id}/raw/{name}"


def audit_csv_file(
    path: Path,
    *,
    window_since: str | None = None,
    window_until: str | None = None,
) -> dict[str, Any]:
    if not path.is_file():
        return {"error": "missing_file", "path": str(path)}
    raw_bytes = path.read_bytes()
    file_sha256 = hashlib.sha256(raw_bytes).hexdigest()
    physical_lines = _physical_line_count(path)
    try:
        rows = read_csv(path)
    except Exception as exc:  # noqa: BLE001 — relatório de auditoria
        return {
            "error": "csv_parse_failed",
            "detail": type(exc).__name__,
            "physical_lines_nonempty": physical_lines,
            "file_sha256": file_sha256,
        }

    invalid: list[dict[str, str]] = []
    ids: list[str] = []
    urls: list[str] = []
    text_hashes: list[str] = []
    empresa_counts: Counter[str] = Counter()
    month_counts: Counter[str] = Counter()
    in_window = 0
    out_window = 0
    invalid_date = 0
    missing_date = 0
    empty_body = 0
    title_only = 0
    missing_title = 0
    duplicate_id: Counter[str] = Counter()

    win0 = _parse_date(window_since or "")
    win1 = _parse_date(window_until or "")

    multiline_extra_physical_lines = max(0, physical_lines - len(rows) - 1)

    for i, row in enumerate(rows):
        rid = str(row.get("id") or "").strip()
        if rid:
            ids.append(rid)
            duplicate_id[rid] += 1
        problems: list[str] = []
        if not rid:
            problems.append("missing_id")
        url = str(row.get("url") or "").strip()
        if not url:
            problems.append("missing_url")
        elif not url.startswith(("http://", "https://")):
            problems.append("invalid_url_scheme")
        else:
            urls.append(normalize_url(url) or url)
        body = (row.get("noticia") or "").strip()
        title = (row.get("titulo") or "").strip()
        if not title:
            missing_title += 1
        if not body:
            empty_body += 1
            problems.append("empty_body")
        elif title and body == title:
            title_only += 1
        if body:
            text_hashes.append(_text_sha(body))
        emp = str(row.get("empresa") or "").strip() or "(vazio)"
        empresa_counts[emp] += 1
        raw_date = str(row.get("data") or "").strip()
        d = _parse_date(raw_date)
        if raw_date and d is None:
            invalid_date += 1
            problems.append("invalid_date")
        elif not raw_date:
            missing_date += 1
            problems.append("missing_date")
        if d:
            month_counts[d.strftime("%Y-%m")] += 1
            if win0 and win1:
                if win0 <= d <= win1:
                    in_window += 1
                else:
                    out_window += 1
        if problems:
            invalid.append({"row_index": str(i), "id": rid, "problems": ",".join(problems)})
        missing_cols = [c for c in _REQUIRED if c not in row]
        if missing_cols:
            invalid.append({"row_index": str(i), "id": rid, "problems": f"missing_columns:{','.join(missing_cols)}"})

    id_dup = sum(1 for c in duplicate_id.values() if c > 1)
    return {
        "file_sha256": file_sha256,
        "physical_lines_nonempty": physical_lines,
        "logical_records": len(rows),
        "multiline_extra_physical_lines": multiline_extra_physical_lines,
        "distinct_ids": len(set(ids)),
        "distinct_urls_normalized": len(set(urls)),
        "distinct_text_sha256": len(set(text_hashes)),
        "duplicate_id_count": id_dup,
        "invalid_row_reports": len(invalid),
        "invalid_samples": invalid[:20],
        "empty_body_count": empty_body,
        "title_only_count": title_only,
        "in_window_count": in_window if win0 and win1 else None,
        "out_window_count": out_window if win0 and win1 else None,
        "invalid_date_count": invalid_date,
        "missing_date_count": missing_date,
        "missing_title_count": missing_title,
        "by_month": dict(sorted(month_counts.items())),
        "by_empresa_top20": dict(empresa_counts.most_common(20)),
        "dedupe_keys_distinct": len({dedupe_key(r) for r in rows if dedupe_key(r)}),
    }


def audit_run(
    *,
    campaign_id: str,
    run_id: str,
    source: str,
    since: str,
    until: str,
) -> dict[str, Any]:
    path = resolve_run_csv(campaign_id=campaign_id, run_id=run_id, source=source)
    stats = audit_csv_file(path, window_since=since, window_until=until)
    return {
        "schema_version": "scrape_csv_run_audit_v1",
        "campaign_id": campaign_id,
        "run_id": run_id,
        "source": source,
        "window_since": since,
        "window_until": until,
        "csv_path": path.name,
        **stats,
    }