"""Comparação corpus histórico vs recoleta (DR-033 / DR-037)."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any

from modules.datasets.corpus_quality import read_csv_dicts
from modules.scrapers import PROJECT_ROOT
from modules.scrapers.schema.csv import dedupe_key, normalize_url


def normalize_url_key(url: str) -> str:
    return normalize_url(url)


class DocumentRelation(str, Enum):
    HISTORICAL_ONLY = "historical_only"
    RECOLLECT_ONLY = "recollect_only"
    SAME_URL_SAME_BODY = "same_url_same_body"
    SAME_URL_CHANGED = "same_url_changed"
    SAME_URL_INCOMPLETE_HIST = "same_url_incomplete_hist"
    POSSIBLE_DUPLICATE = "possible_duplicate"
    NEW_URL_CANDIDATE = "new_url_candidate"


@dataclass(frozen=True)
class ReconcileSummary:
    n_historical: int
    n_recollect_urls: int
    n_url_intersection: int
    n_historical_only: int
    n_recollect_only: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "n_historical": self.n_historical,
            "n_recollect_urls": self.n_recollect_urls,
            "n_url_intersection": self.n_url_intersection,
            "n_historical_only": self.n_historical_only,
            "n_recollect_only": self.n_recollect_only,
        }


@dataclass
class DocumentReconcileSummary:
    by_relation: dict[str, int] = field(default_factory=dict)
    samples: dict[str, list[dict[str, str]]] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {"by_relation": self.by_relation, "samples": self.samples}


def url_set(rows: list[dict[str, str]]) -> set[str]:
    out: set[str] = set()
    for r in rows:
        u = normalize_url(r.get("url", ""))
        if u:
            out.add(u)
    return out


def content_fingerprint(row: dict[str, str]) -> str:
    title = str(row.get("titulo", "")).strip().lower()
    body = str(row.get("noticia", "")).strip().lower()
    payload = f"{title}\n{body}".encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def document_identity(row: dict[str, str]) -> str:
    url_key = normalize_url(row.get("url", ""))
    if url_key:
        return f"url:{url_key}"
    key = dedupe_key(row)
    return key or content_fingerprint(row)


def _title_only_body(row: dict[str, str]) -> bool:
    title = str(row.get("titulo", "")).strip()
    body = str(row.get("noticia", "")).strip()
    return bool(title) and (not body or body == title)


def compare_url_sets(
    historical: list[dict[str, str]],
    recollect: list[dict[str, str]],
) -> ReconcileSummary:
    h = url_set(historical)
    r = url_set(recollect)
    inter = h & r
    return ReconcileSummary(
        n_historical=len(h),
        n_recollect_urls=len(r),
        n_url_intersection=len(inter),
        n_historical_only=len(h - r),
        n_recollect_only=len(r - h),
    )


def reconcile_documents(
    historical: list[dict[str, str]],
    recollect: list[dict[str, str]],
    *,
    sample_limit: int = 5,
) -> DocumentReconcileSummary:
    hist_by_url: dict[str, dict[str, str]] = {}
    for row in historical:
        u = normalize_url(row.get("url", ""))
        if u:
            hist_by_url[u] = row

    rec_by_url: dict[str, dict[str, str]] = {}
    for row in recollect:
        u = normalize_url(row.get("url", ""))
        if u:
            rec_by_url[u] = row

    hist_urls = set(hist_by_url)
    rec_urls = set(rec_by_url)
    summary = DocumentReconcileSummary(by_relation={}, samples={})

    def bump(rel: DocumentRelation, sample: dict[str, str] | None = None) -> None:
        key = rel.value
        summary.by_relation[key] = summary.by_relation.get(key, 0) + 1
        if sample is None:
            return
        bucket = summary.samples.setdefault(key, [])
        if len(bucket) < sample_limit:
            bucket.append(sample)

    for url in hist_urls - rec_urls:
        bump(DocumentRelation.HISTORICAL_ONLY, {"url": url, "id": hist_by_url[url].get("id", "")})

    for url in rec_urls - hist_urls:
        bump(
            DocumentRelation.NEW_URL_CANDIDATE,
            {"url": url, "id": rec_by_url[url].get("id", "")},
        )

    for url in hist_urls & rec_urls:
        hrow = hist_by_url[url]
        rrow = rec_by_url[url]
        hf = content_fingerprint(hrow)
        rf = content_fingerprint(rrow)
        if hf == rf:
            bump(DocumentRelation.SAME_URL_SAME_BODY)
            continue
        if _title_only_body(hrow) and not _title_only_body(rrow):
            bump(
                DocumentRelation.SAME_URL_INCOMPLETE_HIST,
                {"url": url, "historical_id": hrow.get("id", ""), "recollect_id": rrow.get("id", "")},
            )
            continue
        bump(
            DocumentRelation.SAME_URL_CHANGED,
            {"url": url, "historical_id": hrow.get("id", ""), "recollect_id": rrow.get("id", "")},
        )

    return summary


def build_reconcile_inventory(
    historical: list[dict[str, str]],
    recollect: list[dict[str, str]],
    *,
    official_urls: set[str] | None = None,
) -> dict[str, Any]:
    """Inventário integral de decisões (id + relação + hashes)."""
    official_urls = official_urls or set()
    hist_by_url: dict[str, dict[str, str]] = {}
    for row in historical:
        u = normalize_url(row.get("url", ""))
        if u:
            hist_by_url.setdefault(u, row)

    rec_by_url: dict[str, list[dict[str, str]]] = {}
    for row in recollect:
        u = normalize_url(row.get("url", ""))
        if u:
            rec_by_url.setdefault(u, []).append(row)

    decisions: list[dict[str, Any]] = []
    all_urls = set(hist_by_url) | set(rec_by_url)
    for url in sorted(all_urls):
        hrow = hist_by_url.get(url)
        rrows = rec_by_url.get(url) or []
        if hrow and not rrows:
            decisions.append(
                {
                    "url": url,
                    "relation": DocumentRelation.HISTORICAL_ONLY.value,
                    "historical_id": hrow.get("id", ""),
                    "content_sha256_historical": content_fingerprint(hrow),
                }
            )
            continue
        if rrows and not hrow:
            for r in rrows:
                rel = DocumentRelation.NEW_URL_CANDIDATE.value
                if url in official_urls:
                    rel = "new_url_not_in_official_scope"
                decisions.append(
                    {
                        "url": url,
                        "relation": rel,
                        "recollect_id": r.get("id", ""),
                        "content_sha256": content_fingerprint(r),
                    }
                )
            continue
        assert hrow is not None
        hf = content_fingerprint(hrow)
        for r in rrows:
            rf = content_fingerprint(r)
            if hf == rf:
                relation = DocumentRelation.SAME_URL_SAME_BODY.value
            elif _title_only_body(hrow) and not _title_only_body(r):
                relation = DocumentRelation.SAME_URL_INCOMPLETE_HIST.value
            else:
                relation = DocumentRelation.SAME_URL_CHANGED.value
            decisions.append(
                {
                    "url": url,
                    "relation": relation,
                    "historical_id": hrow.get("id", ""),
                    "recollect_id": r.get("id", ""),
                    "content_sha256_historical": hf,
                    "content_sha256_recollect": rf,
                }
            )

    summary = reconcile_documents(historical, recollect).to_dict()
    return {"summary": summary, "decisions": decisions, "n_decisions": len(decisions)}


def write_reconcile_report(
    *,
    historical_csv: Path,
    recollect_glob: str,
    out_path: Path,
) -> dict[str, Any]:
    hist = read_csv_dicts(historical_csv)
    rec_rows: list[dict[str, str]] = []
    for p in sorted(PROJECT_ROOT.glob(recollect_glob)):
        if p.suffix == ".csv":
            rec_rows.extend(read_csv_dicts(p))
    url_summary = compare_url_sets(hist, rec_rows)
    doc_summary = reconcile_documents(hist, rec_rows)
    inventory = build_reconcile_inventory(hist, rec_rows)
    report = {
        "historical_csv": str(historical_csv),
        "historical_sha256": hashlib.sha256(historical_csv.read_bytes()).hexdigest(),
        **url_summary.to_dict(),
        "documents": doc_summary.to_dict(),
        "inventory_n_decisions": inventory["n_decisions"],
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report