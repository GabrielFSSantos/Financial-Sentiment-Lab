"""Esquema canônico do corpus (DR-033) com export compatível 9 colunas."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Mapping

# CSV histórico strict (L2)
LEGACY_STRICT_COLUMNS = (
    "id",
    "data",
    "empresa",
    "setor",
    "ticker",
    "titulo",
    "noticia",
    "fonte",
    "url",
)

QUALITY_RULES_VERSION = "corpus_quality_dr022_v2_20261201"
ELIGIBILITY_RULES_VERSION = "annotation_eligibility_v4_20261201"
SCRAPE_OUTCOME_VERSION = "scrape_outcome_dr034_20261202"
CORPUS_OFFICIAL_VERSION = "corpus_official_pending_20261202"


@dataclass
class CanonicalArticle:
    article_id: str
    legacy_id: str
    title: str
    body_clean: str
    source: str
    published_at: str
    original_url: str
    raw_sha256: str = ""
    clean_text_sha256: str = ""
    extraction_status: str = ""
    quality_status: str = ""
    quality_flags: str = ""
    eligibility_status: str = ""
    reason_codes: str = ""
    run_id: str = ""
    extra: dict[str, Any] = field(default_factory=dict)

    def to_json(self) -> dict[str, Any]:
        return asdict(self)


def export_legacy_row(article: CanonicalArticle | Mapping[str, str]) -> dict[str, str]:
    if isinstance(article, CanonicalArticle):
        return {
            "id": article.article_id,
            "data": article.published_at[:10] if article.published_at else "",
            "empresa": article.extra.get("empresa", "Sabesp"),
            "setor": article.extra.get("setor", "Saneamento"),
            "ticker": article.extra.get("ticker", "SBSP3"),
            "titulo": article.title,
            "noticia": article.body_clean,
            "fonte": article.source,
            "url": article.original_url,
        }
    row = dict(article)
    return {k: str(row.get(k, "")) for k in LEGACY_STRICT_COLUMNS}


def write_canonical_jsonl(path, articles: list[CanonicalArticle]) -> None:
    import json
    from pathlib import Path

    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("w", encoding="utf-8") as fh:
        for art in articles:
            fh.write(json.dumps(art.to_json(), ensure_ascii=False) + "\n")