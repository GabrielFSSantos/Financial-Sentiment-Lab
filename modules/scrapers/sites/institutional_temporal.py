"""Resolução temporal para documentos institucionais (sem datas artificiais)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from pathlib import PurePosixPath

from modules.scrapers.core.search import _date_from_article_url
from modules.scrapers.schema.complementary_evidence import (
    ComplementaryIndexEvidence,
    NON_PUBLICATION_DATE_KINDS,
)


@dataclass(frozen=True)
class TemporalResolution:
    publication_iso: str | None
    precision: str  # day | month | year | unknown
    date_type: str  # publication | url_segment | unknown
    confidence: str  # high | medium | low
    reference_year: int | None
    reference_month: int | None
    evidence: str
    in_analysis_window: bool


_RE_YEAR = re.compile(r"(?<![0-9])(20\d{2})(?![0-9])")
_RE_YEAR_MONTH = re.compile(r"(20\d{2})[-_./](0[1-9]|1[0-2])")


def resolve_institutional_publication(
    *,
    url: str,
    hit_published: str,
    since_date: date,
    until_date: date,
    index_evidence: ComplementaryIndexEvidence | None = None,
) -> TemporalResolution:
    if index_evidence is not None:
        kind = (index_evidence.date_kind or "unknown_date").strip()
        if kind in NON_PUBLICATION_DATE_KINDS and kind != "unknown_date":
            year = None
            month = None
            iso = (index_evidence.date_iso or "")[:10]
            if iso and len(iso) >= 10:
                try:
                    d = date.fromisoformat(iso)
                    year, month = d.year, d.month
                except ValueError:
                    pass
            in_window = False
            if year is not None and month is not None:
                in_window = _month_overlaps_window(year, month, since_date, until_date)
            elif year is not None:
                in_window = since_date.year <= year <= until_date.year
            return TemporalResolution(
                publication_iso=None,
                precision=index_evidence.precision or "unknown",
                date_type="reference",
                confidence="low",
                reference_year=year,
                reference_month=month,
                evidence=f"index_date_kind_{kind}",
                in_analysis_window=in_window,
            )
        if index_evidence.transports_publication_day():
            try:
                pub = date.fromisoformat(index_evidence.date_iso[:10])
                conf = (index_evidence.confidence or "medium").strip().lower()
                if conf not in {"medium", "high"}:
                    conf = "medium"
                return TemporalResolution(
                    publication_iso=pub.isoformat(),
                    precision="day",
                    date_type="publication",
                    confidence=conf,
                    reference_year=pub.year,
                    reference_month=pub.month,
                    evidence="index_publication_hypothesis",
                    in_analysis_window=since_date <= pub <= until_date,
                )
            except ValueError:
                pass

    published_hint = (hit_published or "").strip()[:10]
    if published_hint and len(published_hint) >= 10:
        try:
            pub = date.fromisoformat(published_hint)
            return TemporalResolution(
                publication_iso=pub.isoformat(),
                precision="day",
                date_type="publication",
                confidence="medium",
                reference_year=pub.year,
                reference_month=pub.month,
                evidence="hit_published_unverified_semantics",
                in_analysis_window=since_date <= pub <= until_date,
            )
        except ValueError:
            pass

    url_date = _date_from_article_url(url)
    if url_date is not None:
        return TemporalResolution(
            publication_iso=url_date.isoformat(),
            precision="day",
            date_type="url_segment",
            confidence="low",
            reference_year=url_date.year,
            reference_month=url_date.month,
            evidence="url_path_date_not_publication_proof",
            in_analysis_window=since_date <= url_date <= until_date,
        )

    name = PurePosixPath(url.split("?", 1)[0]).name
    ym = _RE_YEAR_MONTH.search(name)
    if ym:
        year, month = int(ym.group(1)), int(ym.group(2))
        return TemporalResolution(
            publication_iso=None,
            precision="month",
            date_type="reference",
            confidence="low",
            reference_year=year,
            reference_month=month,
            evidence="filename_year_month",
            in_analysis_window=_month_overlaps_window(year, month, since_date, until_date),
        )

    year_only = _RE_YEAR.search(name)
    if year_only:
        year = int(year_only.group(1))
        return TemporalResolution(
            publication_iso=None,
            precision="year",
            date_type="reference",
            confidence="low",
            reference_year=year,
            reference_month=None,
            evidence="filename_year_only",
            in_analysis_window=since_date.year <= year <= until_date.year,
        )

    return TemporalResolution(
        publication_iso=None,
        precision="unknown",
        date_type="unknown",
        confidence="none",
        reference_year=None,
        reference_month=None,
        evidence="none",
        in_analysis_window=False,
    )


def _month_overlaps_window(year: int, month: int, since: date, until: date) -> bool:
    start = date(year, month, 1)
    if month == 12:
        end = date(year, 12, 31)
    else:
        end = date(year, month + 1, 1)
        end = date.fromordinal(end.toordinal() - 1)
    return not (end < since or start > until)