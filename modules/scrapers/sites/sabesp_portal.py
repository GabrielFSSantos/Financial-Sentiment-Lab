"""Adaptadores Sabesp — listagem e artigo via Playwright (WAF bloqueia HTTP simples)."""

from __future__ import annotations

import base64
import binascii
import hashlib
import html as html_lib
import json
import re
from pathlib import Path
from urllib.parse import quote, urlparse

from modules.scrapers.core.html import extract_title, parse_date, parse_html
from modules.scrapers.core.http import fetch_get
from modules.scrapers.core.playwright_html import fetch_page_html
from modules.scrapers.sites.base import SiteScraper


def decode_cms_content(raw: str) -> str:
    """Campo ``content`` da API CMS: HTML em base64 (aceita HTML literal como fallback)."""
    text = str(raw or "").strip()
    if not text:
        return ""
    if "<" in text:
        return text
    try:
        return base64.b64decode(text, validate=True).decode("utf-8")
    except (binascii.Error, ValueError):
        return ""


def cms_detail_url(api_base: str, channels, article_url: str) -> str:
    """Endpoint de detalhe derivado da URL pública (canal pelo caminho, id pelo slug)."""
    path = urlparse(article_url).path.rstrip("/")
    for channel in channels:
        page_path = str(channel.get("page_path") or "").rstrip("/")
        endpoint = str(channel.get("endpoint") or "").strip("/")
        if page_path and endpoint and path.startswith(page_path + "/"):
            slug = path[len(page_path) + 1 :]
            if slug and "/" not in slug:
                return f"{api_base.rstrip('/')}/{endpoint}/{quote(slug)}"
    return ""


def cms_article_html(detail: dict, *, published: str) -> str:
    """Documento HTML mínimo para os gates comuns (título, data e corpo; linha fina fora do corpo)."""
    title = html_lib.escape(str(detail.get("title") or ""))
    body = decode_cms_content(str(detail.get("content") or ""))
    time_tag = f'<time datetime="{html_lib.escape(published)}"></time>' if published else ""
    return (
        f"<html><head><title>{title}</title></head><body><main>"
        f"<h1>{title}</h1>{time_tag}<div class=\"content\">{body}</div>"
        "</main></body></html>"
    )


class SabespPortalScraper(SiteScraper):
    """Central de notícias / utilidade pública."""

    _DATE_IN_PAGE = re.compile(r"(\d{2})/(\d{2})/(\d{4})")

    def _fetch_article(self, hit, **kwargs):
        if str(self.scraping.get("search_strategy", "")).lower() == "sabesp_cms_api":
            return self._fetch_cms_article(hit, **kwargs)
        if not self.scraping.get("playwright_fetch"):
            return super()._fetch_article(hit, **kwargs)
        timeout = float(kwargs.get("timeout", 30.0))
        wait_ms = int(self.scraping.get("playwright_wait_ms", 2500))
        try:
            html = fetch_page_html(hit.url.strip(), timeout=timeout, wait_ms=wait_ms)
        except Exception:
            return super()._fetch_article(hit, **kwargs)
        return super()._fetch_article(hit, prefetched_html=html, **kwargs)

    def _fetch_cms_article(self, hit, **kwargs):
        from modules.scrapers.core.search import _SABESP_CMS_DEFAULT_CHANNELS, sabesp_cms_item_date
        from modules.scrapers.schema.outcomes import ScrapeAttempt, ScrapeOutcome

        api_base = str(self.scraping.get("cms_api_base", ""))
        channels = self.scraping.get("cms_api_channels") or _SABESP_CMS_DEFAULT_CHANNELS
        detail_url = cms_detail_url(api_base, channels, hit.url)
        attempts = kwargs.get("url_attempts")

        def _fail(outcome, detail: str):
            if attempts is not None:
                attempts.append(
                    ScrapeAttempt(
                        url=hit.url.strip(),
                        site_key=self.site.key,
                        outcome=outcome,
                        record_id=None,
                        query=kwargs.get("search_query_label") or None,
                        detail=detail[:240],
                    )
                )

        if not detail_url:
            _fail(ScrapeOutcome.LISTING_CARD, "cms_detail_url_unresolved")
            return None, "reject"
        try:
            response = fetch_get(
                detail_url,
                timeout=float(kwargs.get("timeout", 30.0)),
                headers={"Accept": "application/json", "Origin": str(self.scraping.get("base_url", ""))},
            )
        except Exception as exc:  # noqa: BLE001 — falha operacional registrada
            _fail(ScrapeOutcome.FETCH_ERROR, f"cms_detail:{exc}")
            return None, "operational"
        raw_bytes = response.content
        raw_media_type = str(response.headers.get("Content-Type") or "application/json").split(";")[0].strip()
        encoding = str(getattr(response, "encoding", None) or "utf-8")
        if encoding and encoding.lower() != "utf-8" and "charset=" not in str(
            response.headers.get("Content-Type") or ""
        ).lower():
            raw_media_type = f"{raw_media_type}; charset={encoding}"
        try:
            detail = json.loads(raw_bytes.decode(encoding))
        except json.JSONDecodeError as exc:
            _fail(ScrapeOutcome.SHELL_NO_CONTENT, f"cms_detail_json:{exc}")
            return None, "reject"
        if not isinstance(detail, dict):
            _fail(ScrapeOutcome.SHELL_NO_CONTENT, "cms_detail_not_object")
            return None, "reject"
        published, date_precision = sabesp_cms_item_date(str(detail.get("date") or ""))
        published = published or hit.published
        html = cms_article_html(detail, published=published)
        html_bytes = html.encode("utf-8")
        record, kind = super()._fetch_article(hit, prefetched_html=html, **kwargs)
        if record is not None and kind == "ok":
            from modules.scrapers import PROJECT_ROOT
            from modules.scrapers.core.cvm_ipe_catalog import persist_raw_bytes
            from modules.scrapers.schema.document_meta import append_document_meta, resolve_sidecar_path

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
            article_url = hit.url.strip()
            stored_raw = persist_raw_bytes(
                PROJECT_ROOT / cache_dir,
                stable_id=f"cms_api_{hashlib.sha256(detail_url.encode()).hexdigest()[:20]}",
                payload=raw_bytes,
                source_url=detail_url,
                file_extension=".json",
            )
            stored_html = persist_raw_bytes(
                PROJECT_ROOT / cache_dir,
                stable_id=f"cms_html_{hashlib.sha256(article_url.encode()).hexdigest()[:20]}",
                payload=html_bytes,
                source_url=article_url,
                file_extension=".html",
            )
            body_sha = hashlib.sha256(str(record.get("noticia") or "").encode("utf-8")).hexdigest()
            sidecar = resolve_sidecar_path(
                campaign=campaign,
                site_key=self.site.key,
                scraping=self.scraping,
                defaults=self.defaults,
            )
            append_document_meta(
                sidecar,
                str(record.get("id") or ""),
                {
                    "cms_detail_url": detail_url,
                    "public_url": article_url,
                    "raw_sha256": stored_raw.raw_sha256,
                    "raw_media_type": raw_media_type or "application/json",
                    "raw_snapshot_reference": str(stored_raw.path),
                    "derived_html_sha256": hashlib.sha256(html_bytes).hexdigest(),
                    "derived_html_path": str(stored_html.path),
                    "text_sha256": body_sha,
                    "publication_date": published,
                    "date_precision": date_precision,
                    "adapter_version": "sabesp_cms_api",
                    "cms_article_id": str(detail.get("id") or ""),
                    "extraction": {
                        "extraction_status": "complete",
                        "content_type": "application/json+cms_derived_html",
                        "raw_sha256": stored_raw.raw_sha256,
                        "text_sha256": body_sha,
                    },
                },
                run_id=run_id or None,
            )
        return record, kind

    def _extract_date(self, soup, article_url: str, until_date) -> str:
        """Prefer metadado editorial da página; sufixo DD-MM-YYYY no slug pode ser falso positivo."""
        for selector in ("time[datetime]", ".date time[datetime]", ".date"):
            node = soup.select_one(selector)
            if node is None:
                continue
            raw = str(node.get("datetime") or node.get("content") or node.get_text(" ", strip=True))
            parsed = parse_date(raw)
            if parsed:
                return parsed
            match = self._DATE_IN_PAGE.search(raw)
            if match:
                d, m, y = match.groups()
                return f"{y}-{m}-{d}"
        slug_date = self._date_from_slug(article_url)
        if slug_date:
            return slug_date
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
            parse_mziq_download_url,
        )
        from modules.scrapers.core.pdf import PdfExtractionStatus, fetch_and_extract_pdf
        from modules.scrapers.schema.discovery import DiscoveryReport
        from modules.scrapers.schema.document_meta import append_document_meta, resolve_sidecar_path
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
        run_id = str(self.defaults.get("campaign_run_id", "") or "").strip()
        sidecar = resolve_sidecar_path(
            campaign=campaign,
            site_key=self.site.key,
            scraping=self.scraping,
            defaults=self.defaults,
        )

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
        discovered_unique = len({doc.stable_id for doc in refs_in_window})

        records: list[dict[str, str]] = []
        seen_ids: set[str] = set()
        processed = 0
        pdfs_complete = 0
        outcome_counts: dict[str, int] = {}

        def _bump(key: str) -> None:
            outcome_counts[key] = outcome_counts.get(key, 0) + 1

        for doc in refs_in_window:
            if len(records) >= max_articles:
                break
            dedupe_key = doc.stable_id or doc.download_url
            if dedupe_key in seen_ids:
                _bump(ScrapeOutcome.DUPLICATE.value)
                continue
            seen_ids.add(dedupe_key)
            processed += 1
            legacy_id = parse_mziq_download_url(doc.download_url, expected_company_id=company_id)[1]
            try:
                extracted, raw = fetch_and_extract_pdf(doc.download_url, timeout=timeout)
                stored = persist_raw_bytes(
                    cache_dir,
                    stable_id=doc.stable_id or f"ri_url_{hashlib.sha256(doc.download_url.encode()).hexdigest()[:16]}",
                    payload=raw,
                    source_url=doc.download_url,
                )
            except Exception:
                _bump(ScrapeOutcome.FETCH_ERROR.value)
                continue
            if extracted.status != PdfExtractionStatus.COMPLETE:
                _bump(extracted.status.value)
                append_document_meta(
                    sidecar,
                    f"quarantine_{doc.stable_id or processed}",
                    {
                        "quarantine": True,
                        "url": doc.download_url,
                        "file_id": doc.file_id,
                        "legacy_url_file_id": legacy_id,
                        "identity_source": doc.identity_source,
                        "extraction": extracted.to_meta(),
                        "raw_sha256": stored.raw_sha256,
                    },
                    run_id=run_id or None,
                )
                continue
            if not extracted.is_corpus_eligible(min_chars=min_chars):
                _bump(ScrapeOutcome.PARTIAL_BODY.value)
                continue
            pdfs_complete += 1
            record_id = f"sabesp_ri_{hashlib.sha256((doc.stable_id or doc.download_url).encode()).hexdigest()[:12]}"
            records.append(
                {
                    "id": record_id,
                    "data": doc.published.isoformat(),
                    "empresa": "Sabesp",
                    "setor": "Saneamento",
                    "ticker": "SBSP3",
                    "titulo": f"{doc.category_internal} — {doc.title}",
                    "noticia": extracted.documental_text,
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
                    "api_file_id": doc.api_file_id,
                    "company_id": doc.company_id,
                    "identity_source": doc.identity_source,
                    "legacy_url_file_id": legacy_id,
                    "year": doc.year,
                    "raw_sha256": stored.raw_sha256,
                    "text_sha256": extracted.text_sha256,
                    "extraction": extracted.to_meta(),
                    "pdf_path": str(stored.path),
                },
                run_id=run_id or None,
            )
            _bump(ScrapeOutcome.ELIGIBLE.value)

        limit_hit = len(records) >= max_articles and processed < discovered
        report.urls_found = discovered
        if api_errors:
            report.limits_hit.append(f"mziq_api_errors={api_errors}")
            report.routes_exhausted = False
            report.stop_reason = report.stop_reason or "mziq_partial_api_failure"
        if limit_hit:
            report.limits_hit.append(f"max_articles_per_site={max_articles}")
            report.routes_exhausted = False
            report.stop_reason = "sabesp_ri_article_cap"
        elif not api_errors:
            report.routes_exhausted = True
            report.stop_reason = "mziq_years_scanned"

        outcome = ScrapeOutcome.ELIGIBLE if records else ScrapeOutcome.SHELL_NO_CONTENT
        if limit_hit and records:
            outcome = ScrapeOutcome.LIMIT_ARTICLES_REACHED

        self.last_run_meta = ScrapeRunMeta(
            site_key=self.site.key,
            outcome=outcome,
            detail=(
                f"discovered={discovered} unique={discovered_unique} processed={processed} "
                f"pdf_complete={pdfs_complete} eligible={len(records)} api_errors={api_errors}"
            ),
            hits_seen=discovered_unique,
            records_eligible=len(records),
            discovery=report.to_dict(),
            url_outcomes=outcome_counts,
            recovery_summary={
                "urls_discovered": discovered_unique,
                "refs_listed": discovered,
                "urls_attempted": processed,
                "urls_eligible": len(records),
                "urls_unresolved": max(0, processed - len(records)),
                "pdfs_complete": pdfs_complete,
            },
        )
        return records