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
    """RI — MZIQ filemanager (fatos relevantes e comunicados)."""

    _DEFAULT_CATEGORIES = (
        "cvm-fatos-relevantes",
        "cvm-comunicado-ao-mercado",
        "cvm-avisos-aos-acionistas",
        "cvm-aviso-aos-debenturistas",
    )

    def scrape(self, *, since: str, until: str, state=None):
        from datetime import date
        import hashlib

        from modules.scrapers import PROJECT_ROOT
        from modules.scrapers.core.cvm_ipe_catalog import persist_raw_bytes
        from modules.scrapers.core.mziq_ri import (
            MziqQueryError,
            fetch_documents_for_year,
            list_category_years,
        )
        from modules.scrapers.core.pdf import PdfExtractionStatus, fetch_and_extract_pdf
        from modules.scrapers.schema.discovery import DiscoveryReport
        from modules.scrapers.schema.document_meta import append_document_meta, default_sidecar_path
        from modules.scrapers.schema.outcomes import ScrapeOutcome, ScrapeRunMeta

        since_d = date.fromisoformat(since[:10])
        until_d = date.fromisoformat(until[:10])
        company_id = str(self.scraping.get("mziq_company_id", "")).strip()
        categories = tuple(
            self.scraping.get("ri_categories") or self._DEFAULT_CATEGORIES
        )
        timeout = float(self.defaults.get("request_timeout", 60.0))
        min_chars = int(self.scraping.get("min_article_chars", 200))
        max_articles = int(self.defaults.get("max_articles_per_site", 50))
        fonte = str(self.scraping.get("fonte") or self.site.display_name)
        campaign = str(self.scraping.get("campaign_id", "sabesp_expansao_2026"))
        cache_dir = PROJECT_ROOT / str(
            self.scraping.get(
                "cache_dir",
                "outputs/campaigns/sabesp_expansao_2026/cache/sabesp_ri",
            )
        )
        sidecar = default_sidecar_path(campaign=campaign, site_key=self.site.key)

        report = DiscoveryReport(strategy="mziq_filemanager", queries=("Sabesp",))
        report.routes.append(f"mziq://{company_id}")

        try:
            years = list_category_years(company_id, categories, timeout=timeout)
        except MziqQueryError as exc:
            self.last_run_meta = ScrapeRunMeta(
                site_key=self.site.key,
                outcome=ScrapeOutcome.FETCH_ERROR,
                detail=str(exc)[:200],
                discovery=report.to_dict(),
            )
            return []

        report.query_pages.append({"years_available": years, "categories": list(categories)})

        refs_in_window: list = []
        api_errors = 0
        for year in years:
            if year < since_d.year - 1 or year > until_d.year + 1:
                continue
            try:
                docs = fetch_documents_for_year(
                    company_id,
                    year=year,
                    categories=categories,
                    timeout=timeout,
                )
            except MziqQueryError:
                api_errors += 1
                continue
            for doc in docs:
                if doc.published < since_d or doc.published > until_d:
                    continue
                refs_in_window.append(doc)

        discovered = len(refs_in_window)

        records: list[dict[str, str]] = []
        seen_ids: set[str] = set()
        processed = 0
        pdfs_ok = 0
        outcome_counts: dict[str, int] = {}

        def _bump(key: str) -> None:
            outcome_counts[key] = outcome_counts.get(key, 0) + 1

        for doc in refs_in_window:
            if len(records) >= max_articles:
                break
            if doc.stable_id in seen_ids:
                continue
            seen_ids.add(doc.stable_id)
            processed += 1
            try:
                extracted, raw = fetch_and_extract_pdf(doc.download_url, timeout=timeout)
                stored = persist_raw_bytes(
                    cache_dir,
                    stable_id=doc.stable_id,
                    payload=raw,
                    source_url=doc.download_url,
                )
            except Exception:
                _bump(ScrapeOutcome.FETCH_ERROR.value)
                continue
            if extracted.status not in {
                PdfExtractionStatus.COMPLETE,
                PdfExtractionStatus.PARTIAL,
            }:
                _bump(extracted.status.value)
                continue
            if len(extracted.text) < min_chars:
                _bump(ScrapeOutcome.PARTIAL_BODY.value)
                continue
            pdfs_ok += 1
            record_id = f"sabesp_ri_{hashlib.sha256(doc.stable_id.encode()).hexdigest()[:12]}"
            records.append(
                {
                    "id": record_id,
                    "data": doc.published.isoformat(),
                    "empresa": "Sabesp",
                    "setor": "Saneamento",
                    "ticker": "SBSP3",
                    "titulo": f"{doc.category_internal} — {doc.title}",
                    "noticia": extracted.text,
                    "fonte": fonte,
                    "url": doc.download_url,
                }
            )
            append_document_meta(
                sidecar,
                record_id,
                {
                    "distributor": "MZIQ",
                    "issuer_name": "Sabesp",
                    "category": doc.category_internal,
                    "published_at_utc": doc.published_at_utc,
                    "file_id": doc.file_id,
                    "year": doc.year,
                    "raw_sha256": stored.raw_sha256,
                    "text_sha256": extracted.text_sha256,
                    "extraction": extracted.to_meta(),
                    "pdf_path": str(stored.path),
                },
            )
            _bump(ScrapeOutcome.ELIGIBLE.value)

        limit_hit = len(records) >= max_articles and processed < discovered
        report.urls_found = discovered
        if api_errors:
            report.limits_hit.append(f"mziq_api_errors={api_errors}")
        if limit_hit:
            report.limits_hit.append(f"max_articles_per_site={max_articles}")
            report.routes_exhausted = False
            report.stop_reason = "sabesp_ri_article_cap"
        else:
            report.routes_exhausted = True
            report.stop_reason = "mziq_years_scanned"

        outcome = ScrapeOutcome.ELIGIBLE if records else ScrapeOutcome.SHELL_NO_CONTENT
        if limit_hit and records:
            outcome = ScrapeOutcome.LIMIT_ARTICLES_REACHED

        self.last_run_meta = ScrapeRunMeta(
            site_key=self.site.key,
            outcome=outcome,
            detail=(
                f"discovered={discovered} processed={processed} pdf_ok={pdfs_ok} "
                f"eligible={len(records)} api_errors={api_errors}"
            ),
            hits_seen=discovered,
            records_eligible=len(records),
            discovery=report.to_dict(),
            url_outcomes=outcome_counts,
            recovery_summary={
                "urls_discovered": discovered,
                "urls_attempted": processed,
                "urls_eligible": len(records),
                "urls_unresolved": max(0, processed - len(records)),
                "pdfs_extracted": pdfs_ok,
            },
        )
        return records