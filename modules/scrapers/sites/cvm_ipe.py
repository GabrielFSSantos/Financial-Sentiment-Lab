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
from modules.scrapers.core.pdf import fetch_and_extract_pdf
from modules.scrapers.schema.discovery import DiscoveryReport
from modules.scrapers.schema.outcomes import ScrapeOutcome, ScrapeRunMeta
from modules.scrapers.sites.base import SiteScraper


class CvmIpeScraper(SiteScraper):
    def scrape(self, *, since: str, until: str, state=None):
        since_d = date.fromisoformat(since[:10])
        until_d = date.fromisoformat(until[:10])
        cnpj = str(self.scraping.get("issuer_cnpj", "")).strip()
        cache_dir = Path(
            str(self.scraping.get("cache_dir") or "")
        )
        if not cache_dir.is_absolute():
            cache_dir = PROJECT_ROOT / str(
                self.scraping.get(
                    "cache_dir",
                    "outputs/campaigns/sabesp_expansao_2026/cache/cvm_ipe",
                )
            )
        timeout = float(self.defaults.get("request_timeout", 60.0))
        min_chars = int(self.scraping.get("min_article_chars", 200))
        max_articles = int(self.defaults.get("max_articles_per_site", 50))
        fonte = str(self.scraping.get("fonte") or self.site.display_name)

        report = DiscoveryReport(strategy="cvm_ipe_catalog", queries=(cnpj,))
        zip_resources = list_ipe_zip_resources(timeout=timeout)
        report.routes.extend(r.url for r in zip_resources)
        report.query_pages.append({"zip_years": [r.year for r in zip_resources]})

        records: list[dict[str, str]] = []
        seen_protocols: set[str] = set()
        hits = 0
        pdfs_ok = 0
        errors = 0

        for ref in iter_ipe_documents(
            cnpj=cnpj,
            since=since_d,
            until=until_d,
            cache_dir=cache_dir,
            timeout=timeout,
        ):
            if len(records) >= max_articles:
                break
            if ref.stable_id in seen_protocols:
                continue
            seen_protocols.add(ref.stable_id)
            hits += 1
            title = f"{ref.category} — {ref.subject or ref.doc_type}".strip(" —")
            try:
                extracted, raw = fetch_and_extract_pdf(ref.download_url, timeout=timeout)
                persist_raw_bytes(cache_dir, stable_id=ref.stable_id, payload=raw)
            except Exception:
                errors += 1
                continue
            if len(extracted.text) < min_chars:
                errors += 1
                continue
            pdfs_ok += 1
            record_id = f"cvm_ipe_{hashlib.sha256(ref.stable_id.encode()).hexdigest()[:12]}"
            body_header = (
                f"[IPE protocolo={ref.protocol} versão={ref.version} "
                f"ref={ref.reference_date} entrega={ref.delivery_date}]"
            )
            records.append(
                {
                    "id": record_id,
                    "data": ref.delivery_date,
                    "empresa": "Sabesp",
                    "setor": "Saneamento",
                    "ticker": "SBSP3",
                    "titulo": title,
                    "noticia": f"{body_header}\n\n{extracted.text}",
                    "fonte": fonte,
                    "url": ref.download_url,
                }
            )

        report.urls_found = hits
        report.routes_exhausted = True
        report.stop_reason = "cvm_ipe_index_scanned"
        outcome = ScrapeOutcome.ELIGIBLE if records else ScrapeOutcome.SHELL_NO_CONTENT
        detail = f"hits={hits} pdf_ok={pdfs_ok} errors={errors} eligible={len(records)}"
        self.last_run_meta = ScrapeRunMeta(
            site_key=self.site.key,
            outcome=outcome,
            detail=detail,
            hits_seen=hits,
            records_eligible=len(records),
            discovery=report.to_dict(),
            recovery_summary={
                "urls_discovered": hits,
                "urls_eligible": len(records),
                "urls_rejected_justified": 0,
                "urls_unresolved": max(0, hits - len(records)),
                "pdfs_extracted": pdfs_ok,
            },
        )
        return records