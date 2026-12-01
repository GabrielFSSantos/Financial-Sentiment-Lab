"""Comparação corpus histórico vs recoleta (DR-033)."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from modules.datasets.corpus_quality import read_csv_dicts
from modules.scrapers import PROJECT_ROOT
from modules.scrapers.schema.csv import normalize_url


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


def url_set(rows: list[dict[str, str]]) -> set[str]:
    out: set[str] = set()
    for r in rows:
        u = normalize_url(r.get("url", ""))
        if u:
            out.add(u)
    return out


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
    summary = compare_url_sets(hist, rec_rows)
    report = {
        "historical_csv": str(historical_csv),
        "historical_sha256": hashlib.sha256(historical_csv.read_bytes()).hexdigest(),
        **summary.to_dict(),
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report