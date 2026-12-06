"""Relatório de descoberta por rota (expansão 2026 — contrato P4)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class DiscoveryReport:
    strategy: str
    queries: tuple[str, ...]
    routes: list[str] = field(default_factory=list)
    pages_visited: list[dict[str, Any]] = field(default_factory=list)
    http_errors: list[dict[str, str]] = field(default_factory=list)
    urls_found: int = 0
    urls_duplicate_skipped: int = 0
    urls_filtered_out: int = 0
    limits_hit: list[str] = field(default_factory=list)
    stop_reason: str = ""
    routes_exhausted: bool = False
    discovery_failed: bool = False
    query_pages: list[dict[str, Any]] = field(default_factory=list)

    def record_page(
        self,
        *,
        url: str,
        route: str,
        status: str = "ok",
        urls_added: int = 0,
        error: str = "",
    ) -> None:
        self.pages_visited.append(
            {
                "url": url,
                "route": route,
                "status": status,
                "urls_added": urls_added,
                "error": error[:240] if error else "",
            }
        )
        if error:
            self.http_errors.append({"url": url, "error": error[:240]})

    def to_dict(self) -> dict[str, Any]:
        return {
            "strategy": self.strategy,
            "queries": list(self.queries),
            "routes": list(self.routes),
            "pages_visited": list(self.pages_visited),
            "http_errors": list(self.http_errors),
            "urls_found": self.urls_found,
            "urls_duplicate_skipped": self.urls_duplicate_skipped,
            "urls_filtered_out": self.urls_filtered_out,
            "limits_hit": list(self.limits_hit),
            "stop_reason": self.stop_reason,
            "routes_exhausted": self.routes_exhausted,
            "discovery_failed": self.discovery_failed,
            "query_pages": list(self.query_pages),
        }


def finalize_discovery_report(
    report: DiscoveryReport,
    hits: list[Any],
    *,
    listing_max_pages: int | None = None,
    pages_fetched: int = 0,
    stopped_no_progress: bool = False,
) -> DiscoveryReport:
    report.urls_found = len(hits)
    if listing_max_pages and pages_fetched >= listing_max_pages and not stopped_no_progress:
        report.limits_hit.append(f"listing_max_pages={listing_max_pages}")
        report.routes_exhausted = False
        report.stop_reason = report.stop_reason or "listing_page_cap"
    elif stopped_no_progress:
        report.routes_exhausted = True
        report.stop_reason = report.stop_reason or "listing_no_new_urls"
    elif pages_fetched and not report.limits_hit and report.stop_reason:
        pass
    if report.http_errors and report.urls_found == 0:
        report.discovery_failed = True
        report.stop_reason = report.stop_reason or "http_errors_no_hits"
    return report