"""Exame — descoberta WP-API e fallback de corpo via JSON quando o HTML bloqueia."""

from __future__ import annotations

import json
import re
from urllib.parse import urlparse

from modules.scrapers.core.http import fetch_text
from modules.scrapers.core.html import extract_paragraphs, parse_html
from modules.scrapers.schema.csv import normalize_url
from modules.scrapers.sites.base import SiteScraper


class ExameScraper(SiteScraper):
    _SLUG_RE = re.compile(r"/([^/]+)/?$")

    def _fetch_article(self, hit, **kwargs):
        record, miss = super()._fetch_article(hit, **kwargs)
        if record is not None:
            return record, miss
        api_body = self._body_from_wp_api(hit.url.strip(), timeout=float(kwargs.get("timeout", 30.0)))
        if not api_body:
            return record, miss
        seen_urls = kwargs.get("seen_urls")
        if seen_urls is not None:
            normalized = normalize_url(hit.url.strip())
            if normalized:
                seen_urls.discard(normalized)
        return super()._fetch_article(
            hit.__class__(url=hit.url, title=hit.title or api_body[:80], published=hit.published),
            prefetched_html=self._html_wrapper(api_body, hit),
            **kwargs,
        )

    def _html_wrapper(self, body_text: str, hit) -> str:
        title = (hit.title or "").replace("<", "")
        paras = "".join(f"<p>{line}</p>" for line in body_text.split("\n") if line.strip())
        return f"<html><head><title>{title}</title></head><body><article>{paras}</article></body></html>"

    def _body_from_wp_api(self, article_url: str, *, timeout: float) -> str:
        slug = urlparse(article_url).path.rstrip("/").split("/")[-1]
        if not slug:
            return ""
        api = f"https://exame.com/wp-json/wp/v2/posts?slug={slug}"
        try:
            payload = fetch_text(api, timeout=timeout, headers={"Accept": "application/json"})
            records = json.loads(payload)
        except Exception:
            return ""
        if not isinstance(records, list) or not records:
            return ""
        rendered = records[0].get("content", {})
        if isinstance(rendered, dict):
            html = str(rendered.get("rendered", ""))
        else:
            html = ""
        if not html:
            return ""
        soup = parse_html(html)
        body = extract_paragraphs(soup, "p")
        if not body:
            body = soup.get_text("\n", strip=True)
        return body.strip()