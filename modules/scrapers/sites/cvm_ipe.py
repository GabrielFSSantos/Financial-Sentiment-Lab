"""Catálogo CVM/IPE — identidade cadastral Sabesp (stub de descoberta)."""

from __future__ import annotations

from modules.scrapers.sites.base import SiteScraper
from modules.scrapers.schema.outcomes import ScrapeOutcome, ScrapeRunMeta


class CvmIpeScraper(SiteScraper):
    """Resolve emissor por CNPJ e prepara família documental RI↔CVM (P4)."""

    def scrape(self, *, since: str, until: str, state=None):
        cnpj = str(self.scraping.get("issuer_cnpj", "")).strip()
        self.last_run_meta = ScrapeRunMeta(
            site_key=self.site.key,
            outcome=ScrapeOutcome.SHELL_NO_CONTENT,
            detail=f"cvm_catalog_pending issuer={cnpj or 'missing'}",
            hits_seen=0,
            records_eligible=0,
        )
        return []