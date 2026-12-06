"""Exame — descoberta WP-API e fallback de corpo via JSON quando o HTML bloqueia."""

from __future__ import annotations

import json
from urllib.parse import urlparse

from modules.scrapers.core.http import fetch_text
from modules.scrapers.core.html import extract_paragraphs, parse_html
from modules.scrapers.schema.csv import normalize_url
from modules.scrapers.schema.outcomes import ScrapeOutcome, ScrapeAttempt
from modules.scrapers.sites.base import SiteScraper


class ExameScraper(SiteScraper):
    def _fetch_article(self, hit, **kwargs):
        url_attempts = kwargs.get("url_attempts")
        search_query_label = kwargs.get("search_query_label", "")
        record, miss = super()._fetch_article(hit, **kwargs)
        if record is not None:
            return record, miss
        api_result = self._body_from_wp_api(
            hit.url.strip(),
            timeout=float(kwargs.get("timeout", 30.0)),
        )
        if not api_result:
            return record, miss
        body, meta = api_result
        if url_attempts is not None:
            url_attempts.append(
                ScrapeAttempt(
                    url=hit.url.strip(),
                    site_key=self.site.key,
                    outcome=ScrapeOutcome.EXTRACTION_SUCCESS,
                    query=search_query_label or None,
                    detail=f"wp_json_fallback slug={meta.get('slug','')}",
                    extra={"wp_fallback": meta},
                )
            )
        seen_urls = kwargs.get("seen_urls")
        if seen_urls is not None:
            normalized = normalize_url(hit.url.strip())
            if normalized:
                seen_urls.discard(normalized)
        title = meta.get("title") or hit.title or ""
        return super()._fetch_article(
            hit.__class__(url=hit.url, title=title, published=meta.get("date") or hit.published),
            prefetched_html=self._html_wrapper(body, title),
            **kwargs,
        )

    def _html_wrapper(self, body_text: str, title: str) -> str:
        safe_title = (title or "").replace("<", "")
        paras = "".join(f"<p>{line}</p>" for line in body_text.split("\n") if line.strip())
        return (
            f"<html><head><title>{safe_title}</title>"
            f"<meta property='article:published_time' content='' /></head>"
            f"<body><article>{paras}</article></body></html>"
        )

    def _body_from_wp_api(self, article_url: str, *, timeout: float):
        path_slug = urlparse(article_url).path.rstrip("/").split("/")[-1]
        if not path_slug:
            return None
        api = f"https://exame.com/wp-json/wp/v2/posts?slug={quote_slug(path_slug)}"
        try:
            payload = fetch_text(api, timeout=timeout, headers={"Accept": "application/json"})
            records = json.loads(payload)
        except Exception:
            return None
        if not isinstance(records, list) or not records:
            return None
        record = None
        for item in records:
            if not isinstance(item, dict):
                continue
            link = str(item.get("link", "")).strip()
            slug = str(item.get("slug", "")).strip()
            if slug == path_slug or link.rstrip("/").endswith(path_slug):
                record = item
                break
        if record is None:
            record = records[0]
        slug = str(record.get("slug", "")).strip()
        if slug and slug != path_slug:
            return None
        title_payload = record.get("title")
        title = ""
        if isinstance(title_payload, dict):
            title = str(title_payload.get("rendered", "")).strip()
        rendered = record.get("content", {})
        html = str(rendered.get("rendered", "")) if isinstance(rendered, dict) else ""
        if not html:
            return None
        soup = parse_html(html)
        body = extract_paragraphs(soup, "p")
        if not body:
            body = soup.get_text("\n", strip=True)
        body = body.strip()
        if not body:
            return None
        meta = {
            "slug": slug,
            "title": title,
            "date": str(record.get("date", ""))[:10],
            "link": str(record.get("link", "")),
        }
        return body, meta


def quote_slug(slug: str) -> str:
    from urllib.parse import quote

    return quote(slug, safe="")