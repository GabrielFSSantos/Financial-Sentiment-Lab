"""Coletores de órgãos públicos (HTML + PDF)."""

from __future__ import annotations

import hashlib
import re
from datetime import datetime

from modules.scrapers.core.pdf import PdfExtractionStatus, fetch_and_extract_pdf
from modules.scrapers.core.search import SearchHit
from modules.scrapers.schema.outcomes import ScrapeOutcome
from modules.scrapers.sites.base import SiteScraper

_PDF_URL = re.compile(r"\.pdf(?:\?|$)", re.I)


class InstitutionalPublicScraper(SiteScraper):
    """SiteScraper com extração de PDF quando o hit aponta para documento."""

    def _fetch_article(self, hit: SearchHit, **kwargs):
        article_url = hit.url.strip()
        if _PDF_URL.search(article_url):
            return self._fetch_pdf_article(hit, article_url=article_url, **kwargs)
        return super()._fetch_article(hit, **kwargs)

    def _fetch_pdf_article(
        self,
        hit: SearchHit,
        *,
        article_url: str,
        since_date,
        until_date,
        timeout: float,
        delay: float,
        min_chars: int,
        seen_urls: set[str],
        state,
        collection_mode: str,
        url_attempts=None,
        search_query_label: str = "",
        **_,
    ):
        from modules.scrapers.schema.csv import normalize_url
        from modules.scrapers.pipeline.state import is_url_seen

        normalized = normalize_url(article_url)

        def _log(outcome: ScrapeOutcome, detail: str, record_id: str | None = None) -> None:
            if url_attempts is None:
                return
            from modules.scrapers.schema.outcomes import ScrapeAttempt

            url_attempts.append(
                ScrapeAttempt(
                    url=article_url,
                    site_key=self.site.key,
                    outcome=outcome,
                    record_id=record_id,
                    query=search_query_label or None,
                    detail=detail,
                )
            )

        if not normalized or normalized in seen_urls:
            _log(ScrapeOutcome.DUPLICATE, "seen_in_run")
            return None, "reject"
        if state is not None and is_url_seen(state, normalized):
            _log(ScrapeOutcome.DUPLICATE, "seen_in_state")
            return None, "reject"
        seen_urls.add(normalized)

        try:
            extracted, _raw = fetch_and_extract_pdf(article_url, timeout=timeout)
        except Exception as exc:
            _log(ScrapeOutcome.FETCH_ERROR, str(exc)[:240])
            return None, "operational"
        if extracted.status not in {
            PdfExtractionStatus.COMPLETE,
            PdfExtractionStatus.PARTIAL,
        }:
            _log(ScrapeOutcome.BODY_MISSING, extracted.status.value)
            return None, "reject"
        body = extracted.text.strip()
        title = (hit.title or "").strip() or article_url.rsplit("/", 1)[-1]
        if len(body) < min_chars:
            _log(ScrapeOutcome.PARTIAL_BODY, f"min_chars={min_chars}")
            return None, "reject"

        parsed_date = (hit.published or "")[:10]
        if not parsed_date:
            _log(ScrapeOutcome.DATE_UNRESOLVED, "pdf_no_date")
            return None, "reject"
        article_date = datetime.strptime(parsed_date, "%Y-%m-%d").date()
        if article_date < since_date or article_date > until_date:
            _log(ScrapeOutcome.DATE_OUT_OF_SCOPE, parsed_date)
            return None, "reject"

        matches = self._entity_runtime.match_entities(f"{title} {body}")
        if not matches:
            if collection_mode != "broad" and not self._entity_runtime.matches_sector_keywords(
                body
            ):
                _log(ScrapeOutcome.ENTITY_NOT_FOUND, "no_entity_match")
                return None, "reject"
            empresa = "Sabesp"
            setor = str(self.defaults.get("sector_id", "Saneamento"))
            ticker = "SBSP3"
        else:
            entity = matches[0]
            empresa = entity.company
            setor = entity.sector
            ticker = entity.ticker

        digest = hashlib.sha256(body.encode()).hexdigest()[:12]
        record_id = f"{self.site.key}_{digest}"
        fonte = str(self.scraping.get("fonte") or self.site.display_name)
        record = {
            "id": record_id,
            "data": parsed_date,
            "empresa": empresa,
            "setor": setor,
            "ticker": ticker,
            "titulo": title,
            "noticia": body,
            "fonte": fonte,
            "url": article_url,
        }
        _log(ScrapeOutcome.ELIGIBLE, "pdf_ok", record_id=record_id)
        from modules.scrapers.core.http import sleep

        sleep(delay)
        return record, "ok"