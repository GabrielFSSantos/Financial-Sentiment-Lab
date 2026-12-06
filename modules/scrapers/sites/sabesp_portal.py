"""Adaptadores Sabesp — listagem e artigo via Playwright (WAF bloqueia HTTP simples)."""

from __future__ import annotations

import re

from modules.scrapers.core.html import extract_title, parse_date, parse_html
from modules.scrapers.core.playwright_html import fetch_page_html
from modules.scrapers.sites.base import SiteScraper


class SabespPortalScraper(SiteScraper):
    """Central de notícias / utilidade pública."""

    _DATE_IN_PAGE = re.compile(r"(\d{2})/(\d{2})/(\d{4})")

    def _fetch_article(self, hit, **kwargs):
        if not self.scraping.get("playwright_fetch"):
            return super()._fetch_article(hit, **kwargs)
        timeout = float(kwargs.get("timeout", 30.0))
        wait_ms = int(self.scraping.get("playwright_wait_ms", 2500))
        try:
            html = fetch_page_html(hit.url.strip(), timeout=timeout, wait_ms=wait_ms)
        except Exception:
            return super()._fetch_article(hit, **kwargs)
        return super()._fetch_article(hit, prefetched_html=html, **kwargs)

    def _extract_date(self, soup, article_url: str, until_date) -> str:
        slug_date = self._date_from_slug(article_url)
        if slug_date:
            return slug_date
        node = soup.select_one(".date, time[datetime]")
        if node is not None:
            raw = str(node.get("datetime") or node.get_text(" ", strip=True))
            parsed = parse_date(raw)
            if parsed:
                return parsed
            match = self._DATE_IN_PAGE.search(raw)
            if match:
                d, m, y = match.groups()
                return f"{y}-{m}-{d}"
        return super()._extract_date(soup, article_url, until_date)

    @staticmethod
    def _date_from_slug(article_url: str) -> str:
        from modules.scrapers.core.search import _date_from_article_url

        found = _date_from_article_url(article_url)
        return found.isoformat() if found else ""


class SabespRiScraper(SiteScraper):
    """RI: implementação incremental — permanece stub até mapear listagens públicas."""

    def scrape(self, *, since: str, until: str, state=None):
        from modules.scrapers.schema.outcomes import ScrapeOutcome, ScrapeRunMeta

        self.last_run_meta = ScrapeRunMeta(
            site_key=self.site.key,
            outcome=ScrapeOutcome.SHELL_NO_CONTENT,
            detail="ri_listing_not_implemented",
            hits_seen=0,
            records_eligible=0,
        )
        return []