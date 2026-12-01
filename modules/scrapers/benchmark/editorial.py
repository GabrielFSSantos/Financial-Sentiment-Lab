"""Comparação offline de estratégias de extração editorial."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from modules.scrapers.core.html import extract_paragraphs, extract_title, parse_html


@dataclass(frozen=True)
class ExtractionCandidate:
    label: str
    title: str
    body: str

    @property
    def body_len(self) -> int:
        return len(self.body)

    @property
    def title_eq_body(self) -> bool:
        return self.title.strip() == self.body.strip()

    def to_dict(self) -> dict[str, object]:
        return {
            "label": self.label,
            "title_len": len(self.title),
            "body_len": len(self.body),
            "title_eq_body": self.title_eq_body,
        }


def _article_tag_text(soup) -> str:
    article = soup.find("article")
    if article is None:
        return ""
    return " ".join(p.get_text(" ", strip=True) for p in article.find_all("p"))


def compare_selectors(html: str, selectors: Iterable[tuple[str, str]]) -> list[ExtractionCandidate]:
    soup = parse_html(html)
    title = extract_title(soup) or ""
    out: list[ExtractionCandidate] = []
    for label, selector in selectors:
        body = extract_paragraphs(soup, selector)
        out.append(ExtractionCandidate(label=label, title=title, body=body))
    article_body = _article_tag_text(soup)
    if article_body:
        out.append(ExtractionCandidate(label="article_tag_p", title=title, body=article_body))
    return out


def compare_fixture_html(path: Path, selectors: Iterable[tuple[str, str]]) -> list[ExtractionCandidate]:
    html = path.read_text(encoding="utf-8")
    return compare_selectors(html, selectors)


def pick_recommended(candidates: list[ExtractionCandidate]) -> str | None:
    """Prefere corpo com parágrafos distintos do título e comprimento moderado."""
    ranked = sorted(
        candidates,
        key=lambda c: (
            c.title_eq_body,
            -min(c.body_len, 50_000),
        ),
    )
    if not ranked or ranked[0].title_eq_body and all(c.title_eq_body for c in ranked):
        return None
    for c in ranked:
        if not c.title_eq_body and c.body_len >= 80:
            return c.label
    return ranked[0].label if ranked else None