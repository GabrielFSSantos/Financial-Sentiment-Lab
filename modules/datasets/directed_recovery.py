"""Recuperação dirigida de URLs históricas (separada da descoberta independente)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from modules.datasets.corpus_quality import assess_text, passes_strict_corpus_gate, read_csv_dicts
from modules.datasets.corpus_reconcile import content_fingerprint, normalize_url_key
from modules.scrapers import PROJECT_ROOT
from modules.scrapers.config.loader import load_scrapers_configuration
from modules.scrapers.core.html import extract_paragraphs, extract_title, parse_html
from modules.scrapers.core.http import fetch_text
from modules.scrapers.schema.csv import normalize_url


def _title_only(row: dict[str, str]) -> bool:
    t = (row.get("titulo") or "").strip()
    b = (row.get("noticia") or "").strip()
    return bool(t) and (not b or b == t)


def plan_exame_recovery(
    *,
    strict_csv: Path,
    limit: int = 50,
) -> dict[str, Any]:
    rows = read_csv_dicts(strict_csv)
    targets = [
        r
        for r in rows
        if "exame" in ((r.get("fonte") or "") + (r.get("url") or "")).lower()
        and _title_only(r)
    ]
    plan = [
        {
            "id": r.get("id", ""),
            "url": r.get("url", ""),
            "data": r.get("data", ""),
            "historical_sha256": content_fingerprint(r),
        }
        for r in targets[:limit]
    ]
    return {
        "portal": "exame",
        "n_title_only_total": len(targets),
        "n_planned": len(plan),
        "entries": plan,
    }


def apply_recovery_attempts(
    plan: dict[str, Any],
    *,
    site_key: str = "exame",
    timeout: float = 25.0,
) -> dict[str, Any]:
    configuration = load_scrapers_configuration(project_root=PROJECT_ROOT)
    site = next(s for s in configuration.enabled_sites() if s.key == site_key)
    body_selector = str(site.scraping.get("body_selector", "article p, .mc-article-body p"))
    results: list[dict[str, Any]] = []
    for entry in plan.get("entries") or []:
        url = str(entry.get("url", "")).strip()
        if not url:
            continue
        outcome: dict[str, Any] = {"url": url, "id": entry.get("id", "")}
        try:
            html = fetch_text(url, timeout=timeout)
            soup = parse_html(html)
            title = extract_title(soup) or ""
            body = extract_paragraphs(soup, body_selector)
            q = assess_text(title, body, fonte="Exame", url=url)
            outcome.update(
                {
                    "status": "ok",
                    "title_len": len(title),
                    "body_len": len(body),
                    "content_sha256": content_fingerprint(
                        {"titulo": title, "noticia": body, "url": url}
                    ),
                    "quality_flags": list(q.flags),
                    "strict_gate": passes_strict_corpus_gate(title, body, url=url),
                    "quality_evaluable": q.evaluable_for_annotation,
                }
            )
        except Exception as exc:
            outcome.update({"status": "error", "error": str(exc)[:200]})
        results.append(outcome)
    ok = [r for r in results if r.get("status") == "ok" and r.get("strict_gate")]
    return {
        **plan,
        "site_key": site_key,
        "body_selector": body_selector,
        "n_attempted": len(results),
        "n_recovered_strict": len(ok),
        "results": results,
    }


def write_recovery_manifest(path: Path, payload: dict[str, Any]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return path