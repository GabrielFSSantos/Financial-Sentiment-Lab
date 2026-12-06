"""Catálogo CVM/IPE — descoberta via dados.cvm.gov.br (CKAN)."""

from __future__ import annotations

import json
from modules.scrapers.core.http import fetch_text
from modules.scrapers.schema.discovery import DiscoveryReport
from modules.scrapers.schema.outcomes import ScrapeOutcome, ScrapeRunMeta
from modules.scrapers.sites.base import SiteScraper

_CVM_PACKAGE = "cia_aberta-doc-ipe"
_CVM_API = f"https://dados.cvm.gov.br/api/3/action/package_show?id={_CVM_PACKAGE}"


class CvmIpeScraper(SiteScraper):
    def scrape(self, *, since: str, until: str, state=None):
        cnpj = str(self.scraping.get("issuer_cnpj", "")).strip()
        report = DiscoveryReport(strategy="cvm_ipe_catalog", queries=(cnpj or "sabesp",))
        report.routes.append(_CVM_API)
        resources: list[dict] = []
        try:
            payload = json.loads(
                fetch_text(_CVM_API, timeout=float(self.defaults.get("request_timeout", 30.0)))
            )
            result = payload.get("result") if isinstance(payload, dict) else None
            if isinstance(result, dict):
                resources = [
                    {
                        "name": r.get("name"),
                        "url": r.get("url"),
                        "format": r.get("format"),
                    }
                    for r in (result.get("resources") or [])
                    if isinstance(r, dict)
                ]
        except Exception as exc:
            report.discovery_failed = True
            report.record_page(url=_CVM_API, route="cvm_ckan", status="error", error=str(exc))
            self.last_run_meta = ScrapeRunMeta(
                site_key=self.site.key,
                outcome=ScrapeOutcome.FETCH_ERROR,
                detail="cvm_catalog_fetch_failed",
                hits_seen=0,
                records_eligible=0,
                discovery=report.to_dict(),
            )
            return []

        report.urls_found = len(resources)
        report.routes_exhausted = True
        report.stop_reason = "cvm_catalog_listed"
        report.query_pages.append({"resources": resources[:12], "issuer_cnpj": cnpj})
        self.last_run_meta = ScrapeRunMeta(
            site_key=self.site.key,
            outcome=ScrapeOutcome.SHELL_NO_CONTENT,
            detail=f"cvm_resources={len(resources)} pdf_extract_pending issuer={cnpj}",
            hits_seen=len(resources),
            records_eligible=0,
            discovery=report.to_dict(),
        )
        return []