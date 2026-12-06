"""Comparação offline de estratégias de extração editorial."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from modules.scrapers.core.html import extract_paragraphs, extract_title, parse_html

_BANNER_HINTS = re.compile(
    r"(patrocinad|publicidade|newsletter|assin(e|a)\s|relacionados|leia\s+também)",
    re.I,
)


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

    @property
    def paragraph_count(self) -> int:
        chunks = [p for p in re.split(r"\n\s*\n", self.body.strip()) if p.strip()]
        return max(len(chunks), 1 if self.body.strip() else 0)

    def editorial_score(self) -> tuple[int, int, int, int]:
        """Maior é melhor: (ok_body, paragraphs, -title_eq, -banner_hits)."""
        ok_body = 0 if (not self.title_eq_body and self.body_len >= 80) else -1
        banners = len(_BANNER_HINTS.findall(self.body[:2_000]))
        return (ok_body, self.paragraph_count, 0 if not self.title_eq_body else -1, -banners)

    def to_dict(self) -> dict[str, object]:
        return {
            "label": self.label,
            "title_len": len(self.title),
            "body_len": len(self.body),
            "title_eq_body": self.title_eq_body,
            "paragraph_count": self.paragraph_count,
            "editorial_score": self.editorial_score(),
        }


def _article_tag_text(soup) -> str:
    article = soup.find("article")
    if article is None:
        return ""
    return "\n\n".join(p.get_text(" ", strip=True) for p in article.find_all("p") if p.get_text(strip=True))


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
    if not candidates:
        return None
    ranked = sorted(candidates, key=lambda c: c.editorial_score(), reverse=True)
    best = ranked[0]
    if best.body_len < 80:
        return None
    if best.title_eq_body and best.body_len < 80:
        return None
    if best.paragraph_count <= 1 and best.body_len < 200:
        second = ranked[1] if len(ranked) > 1 else None
        if second and second.body_len > best.body_len and second.paragraph_count > 1:
            best = second
    if best.body_len < 80:
        return None
    return best.label