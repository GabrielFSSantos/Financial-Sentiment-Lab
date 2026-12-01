"""Heurísticas de qualidade textual do corpus (offline, sem HTTP)."""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse

_NAVIGATION_MARKERS = (
    "maiores altas",
    "maiores quedas",
    "mais negociadas",
    "fechamento do dia",
    "destaques dos jornais",
    "confira as principais",
)

_TICKER_RE = re.compile(r"\b[A-Z]{4}[34]\b")
_SABESP_RE = re.compile(r"\b(sabesp|sbsp3)\b", re.IGNORECASE)

HARD_FLAGS = frozenset(
    {"title_only", "body_missing", "likely_navigation", "valor_paywall_url"}
)

SHEET_ACCESS_BLOCK = frozenset(
    {
        "Paywall",
        "Menção Apenas em Rodapé/Link",
        "Link Quebrado",
    }
)


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").strip().lower())


@dataclass(frozen=True)
class QualityAssessment:
    primary_flag: str
    evaluable_for_annotation: bool
    evaluable_for_model: bool
    flags: tuple[str, ...] = field(default_factory=tuple)

    def as_dict(self) -> dict[str, object]:
        return {
            "primary_flag": self.primary_flag,
            "evaluable_for_annotation": self.evaluable_for_annotation,
            "evaluable_for_model": self.evaluable_for_model,
            "flags": list(self.flags),
        }


def assess_text(
    titulo: str,
    noticia: str,
    *,
    fonte: str = "",
    url: str = "",
    status_link_acesso: str = "",
) -> QualityAssessment:
    flags: list[str] = []
    t, b = _norm(titulo), _norm(noticia)

    if not b or len(b) < 40:
        flags.append("body_missing")
    elif t and (t == b or (b.startswith(t) and len(b) - len(t) < 30)):
        flags.append("title_only")
    elif len(b) < 120:
        flags.append("body_short")

    body_lower = (noticia or "").lower()
    title_lower = (titulo or "").lower()
    combined = f"{title_lower} {body_lower}"
    fonte_low = (fonte or "").lower()
    nav_zone = body_lower
    if len(body_lower) > 400:
        cut = max(int(len(body_lower) * 0.55), len(body_lower) - 2500)
        nav_zone = body_lower[cut:]
    if "infomoney" in fonte_low or "money times" in fonte_low:
        if any(m in nav_zone for m in _NAVIGATION_MARKERS):
            flags.append("likely_navigation")
    elif any(m in combined for m in _NAVIGATION_MARKERS):
        flags.append("likely_navigation")
    tickers = _TICKER_RE.findall(noticia or "")
    if len(tickers) >= 8 and not _SABESP_RE.search(combined):
        flags.append("likely_navigation")

    host = urlparse(url or "").netloc.lower()
    if "valor.globo.com" in host and ("body_missing" in flags or "title_only" in flags or len(b) < 120):
        flags.append("valor_paywall_url")

    if status_link_acesso.strip() in SHEET_ACCESS_BLOCK:
        flags.append("sheet_access_blocked")

    hard = HARD_FLAGS.intersection(flags)
    access_block = status_link_acesso.strip() in SHEET_ACCESS_BLOCK or "sheet_access_blocked" in flags

    eval_ann = not hard and not access_block
    eval_model = eval_ann or (flags == ["body_short"])

    primary = "body_ok"
    if flags:
        primary = flags[0]
    if hard:
        primary = sorted(hard)[0]
    elif access_block:
        primary = "sheet_access_blocked"

    return QualityAssessment(
        primary_flag=primary,
        evaluable_for_annotation=eval_ann,
        evaluable_for_model=eval_model and "likely_navigation" not in flags,
        flags=tuple(flags),
    )


def passes_strict_corpus_gate(titulo: str, noticia: str, *, url: str = "") -> bool:
    """Gate mínimo na coleta/merge strict (sem status de planilha)."""
    return assess_text(titulo, noticia, url=url).evaluable_for_model


def audit_csv_rows(
    rows: list[dict[str, str]],
    *,
    id_key: str = "id",
) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    for row in rows:
        nid = row.get(id_key) or row.get("news_id") or row.get("id_noticia") or ""
        q = assess_text(
            row.get("titulo", ""),
            row.get("noticia", ""),
            fonte=row.get("fonte", ""),
            url=row.get("url", ""),
            status_link_acesso=row.get("status_link_acesso", ""),
        )
        out.append(
            {
                "id": nid,
                "fonte": row.get("fonte", ""),
                "primary_flag": q.primary_flag,
                "evaluable_for_annotation": str(q.evaluable_for_annotation),
                "evaluable_for_model": str(q.evaluable_for_model),
                "flags": ";".join(q.flags),
            }
        )
    return out


def write_audit_report(path: Path, rows: list[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        return
    cols = list(rows[0].keys())
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def read_csv_dicts(path: Path) -> list[dict[str, str]]:
    if not path.is_file():
        return []
    limit = 10 * 1024 * 1024
    try:
        csv.field_size_limit(limit)
    except OverflowError:
        csv.field_size_limit(limit)
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))