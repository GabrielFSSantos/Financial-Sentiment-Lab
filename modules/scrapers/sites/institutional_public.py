"""Coletores de órgãos públicos (HTML + PDF)."""

from __future__ import annotations

import hashlib
import re
from datetime import datetime
from pathlib import Path

from modules.scrapers.core.pdf import (
    PdfExtractionStatus,
    extract_pdf_text,
    fetch_and_extract_pdf,
    fetch_binary,
    is_pdf_bytes,
)
from modules.scrapers.core.search import SearchHit
from modules.scrapers.schema.entities import PENDING_COMPANY
from modules.scrapers.schema.outcomes import ScrapeOutcome
from modules.scrapers.sites.base import SiteScraper
from modules.scrapers.sites.institutional_temporal import resolve_institutional_publication

_PDF_URL = re.compile(r"\.pdf(?:\?|#|$)", re.I)


class InstitutionalPublicScraper(SiteScraper):
    """SiteScraper com detecção de PDF por bytes e pertinência estrita à Sabesp."""

    def _fetch_article(self, hit: SearchHit, **kwargs):
        article_url = hit.url.strip()
        if _PDF_URL.search(article_url):
            return self._fetch_pdf_article(hit, article_url=article_url, **kwargs)
        timeout = float(kwargs.get("timeout", 30.0))
        try:
            payload, content_type = fetch_binary(article_url, timeout=timeout)
            if is_pdf_bytes(payload) or "pdf" in content_type.lower():
                extracted = extract_pdf_text(payload)
                return self._finalize_pdf_record(
                    hit,
                    article_url=article_url,
                    extracted=extracted,
                    raw=payload,
                    **kwargs,
                )
        except Exception:
            pass
        return super()._fetch_article(hit, **kwargs)

    def _sniff_binary_article(self, hit: SearchHit, *, article_url: str, **kwargs):
        timeout = float(kwargs.get("timeout", 30.0))
        try:
            payload, content_type = fetch_binary(article_url, timeout=timeout)
        except Exception:
            return None, "operational"
        if is_pdf_bytes(payload) or "pdf" in content_type.lower():
            extracted = extract_pdf_text(payload)
            return self._finalize_pdf_record(
                hit,
                article_url=article_url,
                extracted=extracted,
                raw=payload,
                **kwargs,
            )
        return None, "reject"

    def _fetch_pdf_article(self, hit: SearchHit, *, article_url: str, **kwargs):
        timeout = float(kwargs.get("timeout", 30.0))
        try:
            extracted, raw = fetch_and_extract_pdf(article_url, timeout=timeout)
        except Exception as exc:
            return self._log_pdf_fail(hit, article_url, str(exc), **kwargs)
        return self._finalize_pdf_record(
            hit,
            article_url=article_url,
            extracted=extracted,
            raw=raw,
            **kwargs,
        )

    def _finalize_pdf_record(self, hit, *, article_url, extracted, raw, **kwargs):
        from modules.scrapers.pipeline.state import is_url_seen
        from modules.scrapers.schema.csv import normalize_url

        since_date = kwargs["since_date"]
        until_date = kwargs["until_date"]
        min_chars = kwargs["min_chars"]
        seen_urls = kwargs["seen_urls"]
        state = kwargs.get("state")
        collection_mode = kwargs.get("collection_mode", "strict")
        url_attempts = kwargs.get("url_attempts")
        search_query_label = kwargs.get("search_query_label", "")

        normalized = normalize_url(article_url)

        def _log(outcome: ScrapeOutcome, detail: str, record_id: str | None = None):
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

        campaign = str(self.scraping.get("campaign_id", "sabesp_expansao_2026"))
        run_id = str(self.defaults.get("campaign_run_id", "") or "").strip()
        cache_dir = Path(
            str(
                self.scraping.get(
                    "cache_dir",
                    f"outputs/campaigns/{campaign}/cache/{self.site.key}",
                )
            )
        )
        from modules.scrapers import PROJECT_ROOT
        from modules.scrapers.core.cvm_ipe_catalog import persist_raw_bytes
        from modules.scrapers.schema.document_meta import append_document_meta, resolve_sidecar_path

        stable = f"pub_{hashlib.sha256(article_url.encode()).hexdigest()[:20]}"
        stored = persist_raw_bytes(
            PROJECT_ROOT / cache_dir,
            stable_id=stable,
            payload=raw,
            source_url=article_url,
        )
        sidecar = resolve_sidecar_path(
            campaign=campaign,
            site_key=self.site.key,
            scraping=self.scraping,
            defaults=self.defaults,
        )

        if extracted.status != PdfExtractionStatus.COMPLETE:
            _log(ScrapeOutcome.BODY_MISSING, extracted.status.value)
            append_document_meta(
                sidecar,
                f"quarantine_{stable}",
                {
                    "quarantine": True,
                    "url": article_url,
                    "raw_sha256": stored.raw_sha256,
                    "extraction": extracted.to_meta(),
                },
                run_id=run_id or None,
            )
            return None, "reject"
        body = extracted.documental_text.strip()
        title = (hit.title or "").strip()
        if len(body) < min_chars:
            _log(ScrapeOutcome.PARTIAL_BODY, f"min_chars={min_chars}")
            return None, "reject"

        temporal = resolve_institutional_publication(
            url=article_url,
            hit_published=hit.published or "",
            since_date=since_date,
            until_date=until_date,
        )
        if (
            temporal.precision != "day"
            or not temporal.publication_iso
            or temporal.confidence == "low"
        ):
            _log(
                ScrapeOutcome.DATE_UNRESOLVED,
                f"temporal_{temporal.precision}_{temporal.confidence}",
            )
            append_document_meta(
                sidecar,
                f"quarantine_{stable}",
                {
                    "quarantine": True,
                    "reason": "temporal_precision_insufficient",
                    "url": article_url,
                    "raw_sha256": stored.raw_sha256,
                    "extraction": extracted.to_meta(),
                    "temporal": {
                        "precision": temporal.precision,
                        "reference_year": temporal.reference_year,
                        "reference_month": temporal.reference_month,
                        "evidence": temporal.evidence,
                        "in_analysis_window": temporal.in_analysis_window,
                        "discovery_published": hit.published,
                    },
                },
                run_id=run_id or None,
            )
            return None, "reject"
        parsed_date = temporal.publication_iso
        article_date = datetime.strptime(parsed_date, "%Y-%m-%d").date()
        if article_date < since_date or article_date > until_date:
            _log(ScrapeOutcome.DATE_OUT_OF_SCOPE, parsed_date)
            return None, "reject"

        matches = self._entity_runtime.match_entities(f"{title} {body}")
        if not matches:
            _log(ScrapeOutcome.ENTITY_NOT_FOUND, "sabesp_required")
            return None, "reject"
        entity = matches[0]
        if entity.company == PENDING_COMPANY:
            _log(ScrapeOutcome.ENTITY_NOT_SUBSTANTIVE, "entity_pending")
            return None, "reject"

        seen_urls.add(normalized)
        digest = hashlib.sha256(body.encode()).hexdigest()[:12]
        record_id = f"{self.site.key}_{digest}"
        fonte = str(self.scraping.get("fonte") or self.site.display_name)
        record = {
            "id": record_id,
            "data": parsed_date,
            "empresa": entity.company,
            "setor": entity.sector,
            "ticker": entity.ticker,
            "titulo": title or "(título não confirmado)",
            "noticia": body,
            "fonte": fonte,
            "url": article_url,
        }
        append_document_meta(
            sidecar,
            record_id,
            {
                "raw_sha256": stored.raw_sha256,
                "text_sha256": extracted.text_sha256,
                "extraction": extracted.to_meta(),
                "discovery_published": hit.published,
                "temporal": {
                    "precision": temporal.precision,
                    "evidence": temporal.evidence,
                    "publication_iso": temporal.publication_iso,
                },
                "pdf_path": str(stored.path),
            },
            run_id=run_id or None,
        )
        _log(ScrapeOutcome.ELIGIBLE, "pdf_complete", record_id=record_id)
        from modules.scrapers.core.http import sleep

        sleep(float(kwargs.get("delay", 2.0)))
        return record, "ok"

    def _log_pdf_fail(self, hit, article_url, message, **kwargs):
        url_attempts = kwargs.get("url_attempts")
        if url_attempts is not None:
            from modules.scrapers.schema.outcomes import ScrapeAttempt

            url_attempts.append(
                ScrapeAttempt(
                    url=article_url,
                    site_key=self.site.key,
                    outcome=ScrapeOutcome.FETCH_ERROR,
                    detail=message[:200],
                )
            )
        return None, "operational"