"""CVM/IPE — índice anual oficial + download e extração de PDF."""

from __future__ import annotations

import hashlib
from datetime import date
from pathlib import Path

from modules.scrapers import PROJECT_ROOT
from modules.scrapers.core.cvm_ipe_catalog import (
    iter_ipe_documents,
    list_ipe_zip_resources,
    persist_raw_bytes,
)
from modules.scrapers.core.pdf import PdfExtractionStatus, fetch_and_extract_pdf
from modules.scrapers.schema.discovery import DiscoveryReport
from modules.scrapers.schema.document_meta import append_document_meta, resolve_sidecar_path
from modules.scrapers.schema.outcomes import ScrapeOutcome, ScrapeRunMeta
from modules.scrapers.sites.base import SiteScraper


class CvmIpeScraper(SiteScraper):
    def scrape(self, *, since: str, until: str, state=None):
        since_d = date.fromisoformat(since[:10])
        until_d = date.fromisoformat(until[:10])
        cnpj = str(self.scraping.get("issuer_cnpj", "")).strip()
        cache_dir = PROJECT_ROOT / str(
            self.scraping.get(
                "cache_dir",
                "outputs/campaigns/sabesp_expansao_2026/cache/cvm_ipe",
            )
        )
        campaign = str(self.scraping.get("campaign_id", "sabesp_expansao_2026"))
        run_id = str(self.defaults.get("campaign_run_id", "") or "").strip()
        sidecar = resolve_sidecar_path(
            campaign=campaign,
            site_key=self.site.key,
            scraping=self.scraping,
            defaults=self.defaults,
        )
        timeout = float(self.defaults.get("request_timeout", 60.0))
        min_chars = int(self.scraping.get("min_article_chars", 200))
        max_articles = int(self.defaults.get("max_articles_per_site", 50))
        fonte = str(self.scraping.get("fonte") or self.site.display_name)

        zip_resources = list_ipe_zip_resources(timeout=timeout, cache_dir=cache_dir)
        refs = list(
            iter_ipe_documents(
                cnpj=cnpj,
                since=since_d,
                until=until_d,
                cache_dir=cache_dir,
                timeout=timeout,
                zip_resources=zip_resources,
            )
        )
        discovered = len(refs)

        report = DiscoveryReport(strategy="cvm_ipe_catalog", queries=(cnpj,))
        report.routes.extend(r.url for r in zip_resources)
        report.query_pages.append(
            {"zip_years": [r.year for r in zip_resources], "discovered": discovered}
        )

        records: list[dict[str, str]] = []
        seen_protocols: set[str] = set()
        processed = 0
        pdfs_complete = 0
        outcome_counts: dict[str, int] = {}

        def _bump(key: str) -> None:
            outcome_counts[key] = outcome_counts.get(key, 0) + 1

        for ref in refs:
            if len(records) >= max_articles:
                break
            if ref.stable_id in seen_protocols:
                continue
            seen_protocols.add(ref.stable_id)
            processed += 1
            title = f"{ref.category} — {ref.subject or ref.doc_type}".strip(" —")
            try:
                extracted, raw = fetch_and_extract_pdf(ref.download_url, timeout=timeout)
                stored = persist_raw_bytes(
                    cache_dir,
                    stable_id=ref.stable_id,
                    payload=raw,
                    source_url=ref.download_url,
                )
            except Exception as exc:
                _bump(ScrapeOutcome.FETCH_ERROR.value)
                continue
            if extracted.status != PdfExtractionStatus.COMPLETE:
                _bump(extracted.status.value)
                append_document_meta(
                    sidecar,
                    f"quarantine_{ref.stable_id}",
                    {
                        "quarantine": True,
                        "protocol": ref.protocol,
                        "url": ref.download_url,
                        "raw_sha256": stored.raw_sha256,
                        "extraction": extracted.to_meta(),
                    },
                    run_id=run_id or None,
                )
                continue
            if not extracted.is_corpus_eligible(min_chars=min_chars):
                _bump(ScrapeOutcome.PARTIAL_BODY.value)
                continue
            pdfs_complete += 1
            record_id = f"cvm_ipe_{hashlib.sha256(ref.stable_id.encode()).hexdigest()[:12]}"
            records.append(
                {
                    "id": record_id,
                    "data": ref.delivery_date,
                    "empresa": "Sabesp",
                    "setor": "Saneamento",
                    "ticker": "SBSP3",
                    "titulo": title,
                    "noticia": extracted.documental_text,
                    "fonte": fonte,
                    "url": ref.download_url,
                }
            )
            append_document_meta(
                sidecar,
                record_id,
                {
                    "issuer_cnpj": ref.cnpj,
                    "cvm_code": ref.cvm_code,
                    "issuer_name": ref.company_name,
                    "distributor": "CVM",
                    "category": ref.category,
                    "doc_type": ref.doc_type,
                    "species": ref.species,
                    "subject": ref.subject,
                    "protocol": ref.protocol,
                    "version": ref.version,
                    "presentation_type": ref.presentation_type,
                    "reference_date": ref.reference_date,
                    "delivery_date": ref.delivery_date,
                    "source_year": ref.source_year,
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
        if limit_hit:
            report.limits_hit.append(f"max_articles_per_site={max_articles}")
            report.routes_exhausted = False
            report.stop_reason = "cvm_ipe_article_cap"
        else:
            report.routes_exhausted = True
            report.stop_reason = "cvm_ipe_index_scanned"

        unresolved = max(0, processed - len(records))
        outcome = ScrapeOutcome.ELIGIBLE if records else ScrapeOutcome.SHELL_NO_CONTENT
        if limit_hit and records:
            outcome = ScrapeOutcome.LIMIT_ARTICLES_REACHED
        detail = (
            f"discovered={discovered} processed={processed} pdf_complete={pdfs_complete} "
            f"eligible={len(records)}"
        )
        self.last_run_meta = ScrapeRunMeta(
            site_key=self.site.key,
            outcome=outcome,
            detail=detail,
            hits_seen=discovered,
            records_eligible=len(records),
            discovery=report.to_dict(),
            url_outcomes=outcome_counts,
            recovery_summary={
                "urls_discovered": discovered,
                "urls_attempted": processed,
                "urls_eligible": len(records),
                "urls_unresolved": unresolved,
                "pdfs_complete": pdfs_complete,
            },
        )
        return records