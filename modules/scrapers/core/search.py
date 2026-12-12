"""Estratégias de busca por portal (API-first)."""

from __future__ import annotations

import hashlib
import html
import json
import logging
import os
import re
from dataclasses import dataclass
from datetime import date, datetime
from email.utils import parsedate_to_datetime
from typing import Any, Iterable, Mapping
from urllib.parse import parse_qs, quote_plus, unquote, urljoin, urlparse, urlunparse, parse_qsl, urlencode
from xml.etree import ElementTree as ET

from modules.scrapers.core.html import extract_links, parse_html
from modules.scrapers.core.http import fetch_get, fetch_text
from modules.scrapers.schema.discovery import DiscoveryReport, finalize_discovery_report

logger = logging.getLogger(__name__)

_ARTICLE_DATE_IN_URL = re.compile(r"/(\d{4})/(\d{2})/(\d{2})/")
_AB_NOTICIA_DATE = re.compile(r"/noticia/(\d{4})-(\d{2})/(\d{2})/")
_AB_NOTICIA_YM = re.compile(r"/noticia/(\d{4})-(\d{2})/")
_SABESP_SLUG_DATE = re.compile(r"-(\d{2})-(\d{2})-(\d{4})(?:/)?$")
_ARSESP_PDF_YEAR = re.compile(r"/ldl\d*[ _]?(\d{4})\.pdf", re.I)


@dataclass(frozen=True)
class SearchHit:
    url: str
    title: str = ""
    published: str = ""
    index_evidence: Any = None  # ComplementaryIndexEvidence | None (evita import circular)


@dataclass(frozen=True)
class QueryDebugStats:
    query: str
    raw_count: int
    filtered_count: int
    in_window_count: int
    samples: tuple[tuple[str, str], ...]


def discover_links_with_report(
    *,
    strategy: str,
    queries: Iterable[str],
    scraping: Mapping[str, Any],
    timeout: float,
    since: str = "",
    until: str = "",
) -> tuple[list[SearchHit], DiscoveryReport]:
    normalized = str(strategy or "html").strip().lower()
    query_tuple = tuple(str(q) for q in queries if str(q).strip())
    report = DiscoveryReport(strategy=normalized, queries=query_tuple)
    scraping_with_dates = dict(scraping)
    if since:
        scraping_with_dates.setdefault("api_after", f"{since}T00:00:00")
        scraping_with_dates.setdefault("rss_since", since)
        scraping_with_dates.setdefault("playwright_since", since)
        scraping_with_dates.setdefault("sitemap_since", since)
        scraping_with_dates.setdefault("listing_since", since)
    if until:
        scraping_with_dates.setdefault("api_before", f"{until}T23:59:59")
        scraping_with_dates.setdefault("rss_until", until)
        scraping_with_dates.setdefault("playwright_until", until)
        scraping_with_dates.setdefault("sitemap_until", until)
        scraping_with_dates.setdefault("listing_until", until)
    if since and until:
        if not scraping_with_dates.get("playwright_allow_undated_candidates"):
            scraping_with_dates.setdefault("discovery_strict_window", True)

    if normalized == "wordpress_api":
        hits, report = _wordpress_api(
            scraping=scraping_with_dates,
            queries=queries,
            timeout=timeout,
            report=report,
        )
        report.urls_found = len(hits)
        return hits, report
    if normalized == "drupal_fulltext":
        hits, report = _drupal_fulltext(
            scraping=scraping_with_dates,
            queries=queries,
            timeout=timeout,
            report=report,
        )
        report.urls_found = len(hits)
        return hits, report
    if normalized in {"sitemap_query", "sitemap"}:
        hits = _sitemap_query(scraping=scraping_with_dates, queries=queries, timeout=timeout)
        report.routes.append("sitemap")
        max_p = int(scraping_with_dates.get("sitemap_max_pages", 1))
        if max_p > 1:
            report.limits_hit.append(f"sitemap_max_pages={max_p}")
            report.routes_exhausted = False
            report.stop_reason = "sitemap_page_cap"
        else:
            report.routes_exhausted = True
            report.stop_reason = "sitemap_pass"
        report.urls_found = len(hits)
        return hits, report
    if normalized in {"listing_crawl", "html_listing"}:
        hits, listing_report = _html_listing(
            scraping=scraping_with_dates, queries=queries, timeout=timeout
        )
        return hits, listing_report
    if normalized == "sabesp_cms_api":
        hits, report = _sabesp_cms_api(
            scraping=scraping_with_dates,
            since=since,
            until=until,
            timeout=timeout,
            report=report,
        )
        report.urls_found = len(hits)
        return hits, report
    if normalized == "playwright_listing":
        hits = _playwright_listing(scraping=scraping_with_dates, queries=queries, timeout=timeout)
        report.routes.append("playwright_listing")
        report.limits_hit.append("playwright_listing")
        report.routes_exhausted = False
        report.stop_reason = "playwright_listing_cap"
        report.urls_found = len(hits)
        return hits, report
    if normalized == "rss":
        hits = _rss_feed(scraping=scraping_with_dates, queries=queries, timeout=timeout)
        report.routes.append(scraping_with_dates.get("rss_url") or "rss")
        report.routes_exhausted = False
        report.stop_reason = "rss_feed_current_window"
        report.urls_found = len(hits)
        return hits, report
    if normalized == "route_listing":
        hits, report = _route_listing(
            scraping=scraping_with_dates,
            queries=queries,
            timeout=timeout,
            report=report,
        )
        report.urls_found = len(hits)
        return hits, report
    if normalized == "playwright":
        hits, report = _playwright_search_report(
            scraping=scraping_with_dates,
            queries=queries,
            timeout=timeout,
            report=report,
        )
        report.urls_found = len(hits)
        return hits, report
    hits = _html_search(scraping=scraping_with_dates, queries=queries, timeout=timeout)
    report.routes.append("html_search")
    report.routes_exhausted = False
    report.stop_reason = "html_search"
    report.urls_found = len(hits)
    return hits, report


def discover_links(
    *,
    strategy: str,
    queries: Iterable[str],
    scraping: Mapping[str, Any],
    timeout: float,
    since: str = "",
    until: str = "",
) -> list[SearchHit]:
    hits, _report = discover_links_with_report(
        strategy=strategy,
        queries=queries,
        scraping=scraping,
        timeout=timeout,
        since=since,
        until=until,
    )
    return hits


def debug_discover_links(
    *,
    scraping: Mapping[str, Any],
    queries: Iterable[str],
    timeout: float,
    since: str = "",
    until: str = "",
) -> list[QueryDebugStats]:
    """Diagnóstico de descoberta: Playwright ou estratégia nativa do portal."""
    scraping_with_dates = dict(scraping)
    if since:
        scraping_with_dates["playwright_since"] = since
    if until:
        scraping_with_dates["playwright_until"] = until

    strategy = str(scraping.get("search_strategy") or "playwright").strip().lower()
    stats: list[QueryDebugStats] = []
    for query in queries:
        if strategy != "playwright":
            hits, _report = discover_links_with_report(
                strategy=strategy,
                queries=(str(query),),
                scraping=scraping_with_dates,
                timeout=timeout,
                since=since,
                until=until,
            )
            since_d = date.fromisoformat(since[:10]) if since else None
            until_d = date.fromisoformat(until[:10]) if until else None
            in_window: list[str] = []
            for hit in hits:
                url = str(hit.url or "")
                if not url:
                    continue
                item_date = _date_from_article_url(url) or (
                    date.fromisoformat(str(hit.published or "")[:10])
                    if hit.published
                    else None
                )
                if since_d and until_d and item_date:
                    if since_d <= item_date <= until_d:
                        in_window.append(url)
                elif since_d is None or until_d is None:
                    in_window.append(url)
            samples: list[tuple[str, str]] = []
            for link in in_window[:5]:
                item_date = _date_from_article_url(link)
                samples.append((link, item_date.isoformat() if item_date else "?"))
            stats.append(
                QueryDebugStats(
                    query=str(query),
                    raw_count=len(hits),
                    filtered_count=len(hits),
                    in_window_count=len(in_window),
                    samples=tuple(samples),
                )
            )
            continue

        link_sets = _playwright_collect_query(
            scraping=scraping_with_dates,
            query=str(query),
            timeout=timeout,
        )
        samples = []
        for link in link_sets.in_window[:5]:
            item_date = _date_from_article_url(link)
            samples.append((link, item_date.isoformat() if item_date else "?"))
        stats.append(
            QueryDebugStats(
                query=str(query),
                raw_count=len(link_sets.raw),
                filtered_count=len(link_sets.filtered),
                in_window_count=len(link_sets.in_window),
                samples=tuple(samples),
            )
        )
    return stats


def _resolve_search_result_url(href: str) -> str:
    """Resolve redirects da busca Globo (measures.globo.com) para URL do artigo."""
    raw = str(href or "").strip()
    if not raw:
        return ""
    if "measures.globo.com" in raw:
        parsed = urlparse(raw)
        target = parse_qs(parsed.query).get("u", [""])[0]
        if target:
            return unquote(target)
    return raw


def _date_from_article_url(url: str) -> date | None:
    raw = str(url or "")
    for pattern in (_AB_NOTICIA_DATE, _ARTICLE_DATE_IN_URL):
        match = pattern.search(raw)
        if match:
            try:
                return date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
            except ValueError:
                pass
    ym = _AB_NOTICIA_YM.search(raw)
    if ym:
        try:
            return date(int(ym.group(1)), int(ym.group(2)), 1)
        except ValueError:
            return None
    sab = _SABESP_SLUG_DATE.search(raw.rstrip("/").split("/")[-1])
    if sab:
        try:
            return date(int(sab.group(3)), int(sab.group(2)), int(sab.group(1)))
        except ValueError:
            return None
    arsesp_year = _ARSESP_PDF_YEAR.search(raw)
    if arsesp_year:
        try:
            return date(int(arsesp_year.group(1)), 7, 1)
        except ValueError:
            return None
    return None


def _discovery_strict_window(scraping: Mapping[str, Any]) -> bool:
    return bool(scraping.get("discovery_strict_window"))


def _url_passes_analysis_window(
    url: str,
    *,
    since_date: date | None,
    until_date: date | None,
    lastmod_date: date | None = None,
    strict: bool,
) -> bool:
    has_date = _date_from_article_url(url)
    if has_date is not None:
        if since_date is not None and has_date < since_date:
            return False
        if until_date is not None and has_date > until_date:
            return False
        return True
    if lastmod_date is not None:
        if since_date is not None and lastmod_date < since_date:
            return False
        if until_date is not None and lastmod_date > until_date:
            return False
        return True
    return not strict


def _is_low_value_nav_url(link: str) -> bool:
    parsed = urlparse(link)
    path = (parsed.path or "").lower().rstrip("/")
    if link.rstrip().endswith("#"):
        return True
    if path in {"", "/home", "/register", "/forgot", "/login"}:
        return True
    return False


def _discovery_seeds_enabled(scraping: Mapping[str, Any]) -> bool:
    """Seeds são recuperação complementar — não entram na descoberta nativa padrão."""
    if scraping.get("enable_discovery_seed_urls"):
        return True
    return os.environ.get("SCRAPERS_ALLOW_DISCOVERY_SEEDS", "").strip() in {"1", "true", "yes"}


def _apply_discovery_seed_urls(
    hits: list[SearchHit],
    *,
    scraping: Mapping[str, Any],
    seen: set[str],
) -> None:
    if not _discovery_seeds_enabled(scraping):
        return
    seeds = scraping.get("discovery_seed_urls") or []
    if isinstance(seeds, str):
        seeds = [seeds]
    for raw in seeds:
        url = str(raw).strip()
        if not url or url in seen:
            continue
        seen.add(url)
        url_date = _date_from_article_url(url)
        published = url_date.isoformat() if url_date else ""
        hits.append(SearchHit(url=url, title="", published=published))


def _link_in_date_window(
    link: str,
    *,
    since_date: date | None,
    until_date: date | None,
    strict: bool = False,
) -> bool:
    item_date = _date_from_article_url(link)
    if item_date is None:
        return not strict
    if since_date is not None and item_date < since_date:
        return False
    if until_date is not None and item_date > until_date:
        return False
    return True


def _build_paginated_search_url(
    template: str,
    query: str,
    page: int,
    *,
    page_param: str = "page",
) -> str:
    base = template.format(query=quote_plus(str(query)))
    if page <= 1:
        return base
    parsed = urlparse(base)
    if page_param.startswith("/"):
        suffix = page_param.replace("{page}", str(page))
        return urljoin(base, suffix.lstrip("/"))
    params = [(key, value) for key, value in parse_qsl(parsed.query, keep_blank_values=True) if key != page_param]
    params.append((page_param, str(page)))
    return urlunparse(parsed._replace(query=urlencode(params)))


def _apply_globo_date_filter(page, since_date: date | None, until_date: date | None) -> None:
    """Aplica 'Período personalizado' na busca Globo (Valor/G1)."""
    if since_date is None or until_date is None:
        return
    try:
        page.get_by_text("FILTRAR POR DATA", exact=False).first.click(timeout=5000)
        page.wait_for_timeout(500)
        page.get_by_text("Período personalizado", exact=False).first.click(timeout=5000)
        page.wait_for_timeout(500)
        inputs = page.locator("input[placeholder='dd/mm/aaaa']")
        inputs.nth(0).fill(since_date.strftime("%d/%m/%Y"))
        inputs.nth(1).fill(until_date.strftime("%d/%m/%Y"))
        page.locator("button:has-text('Aplicar')").first.click(timeout=5000)
        page.wait_for_timeout(3000)
    except Exception as exc:
        logger.warning("Falha ao aplicar filtro de data Globo: %s", exc)


def _playwright_scroll(page, steps: int) -> None:
    for _ in range(max(0, steps)):
        page.evaluate("window.scrollBy(0, Math.max(window.innerHeight, 600))")
        page.wait_for_timeout(500)


@dataclass
class _PlaywrightLinkSets:
    raw: list[str]
    filtered: list[str]
    in_window: list[str]
    hits: list[SearchHit]


def _route_listing(
    *,
    scraping: Mapping[str, Any],
    queries: Iterable[str],
    timeout: float,
    report: DiscoveryReport,
) -> tuple[list[SearchHit], DiscoveryReport]:
    routes_raw = _consolidated_route_urls(scraping)
    link_selector = str(scraping.get("link_selector", "a[href]"))
    base_url = str(scraping.get("base_url", "")).strip()
    exclude = tuple(str(item) for item in scraping.get("link_exclude_substrings") or ())
    article_pattern = scraping.get("article_url_pattern")
    pattern = re.compile(str(article_pattern)) if article_pattern else None
    since_date = _parse_iso_date(str(scraping.get("listing_since", ""))[:10])
    until_date = _parse_iso_date(str(scraping.get("listing_until", ""))[:10])
    hits: list[SearchHit] = []
    seen: set[str] = set()
    use_playwright = bool(scraping.get("route_listing_playwright"))
    report.routes.append("route_listing")
    for route in routes_raw:
        route_url = str(route).strip()
        if not route_url:
            continue
        if use_playwright:
            pseudo = dict(scraping)
            pseudo["playwright_listing_urls"] = [route_url]
            pseudo.pop("search_url", None)
            link_sets = _playwright_collect_query(
                scraping=pseudo,
                query="",
                timeout=timeout,
            )
            report.query_pages.append(
                {
                    "route": route_url,
                    "raw_links": len(link_sets.raw),
                    "filtered": len(link_sets.filtered),
                    "in_window": len(link_sets.in_window),
                    "hits": len(link_sets.hits),
                }
            )
            for hit in link_sets.hits:
                if hit.url in seen:
                    continue
                seen.add(hit.url)
                hits.append(hit)
            continue
        try:
            listing_html = fetch_text(route_url, timeout=timeout)
        except Exception as exc:
            report.record_page(url=route_url, route="route_listing", status="error", error=str(exc))
            continue
        before = len(hits)
        _html_listing_collect_from_html(
            listing_html,
            base_url=route_url,
            link_selector=link_selector,
            exclude=exclude,
            pattern=pattern,
            query_terms=tuple(str(q).lower() for q in queries if str(q).strip()),
            match_in_url_only=bool(scraping.get("listing_match_url_only")),
            since_date=since_date,
            until_date=until_date,
            seen=seen,
            hits=hits,
            strict=_discovery_strict_window(scraping),
        )
        added = len(hits) - before
        report.record_page(url=route_url, route="route_listing", status="ok", urls_added=added)
        report.query_pages.append(
            {
                "route": route_url,
                "added": added,
                "route_status": "partial_no_pagination" if use_playwright else "static_fetch",
            }
        )
    routes_attempted = sum(
        1
        for page in report.query_pages
        if isinstance(page, dict) and page.get("route")
    )
    routes_with_errors = sum(
        1
        for evt in getattr(report, "pages", []) or []
        if isinstance(evt, dict) and evt.get("route") == "route_listing" and evt.get("status") == "error"
    )
    if hits:
        report.routes_exhausted = False
        report.stop_reason = "route_listing_hits"
    elif routes_attempted > 0 and routes_with_errors >= routes_attempted:
        report.routes_exhausted = False
        report.discovery_failed = True
        report.stop_reason = "route_listing_all_errors"
    else:
        report.routes_exhausted = False
        report.stop_reason = "route_listing_no_hits" if routes_attempted > 0 else "route_listing_pass"
    _apply_discovery_seed_urls(hits, scraping=scraping, seen=seen)
    return hits, report


def _playwright_search_report(
    *,
    scraping: Mapping[str, Any],
    queries: Iterable[str],
    timeout: float,
    report: DiscoveryReport,
) -> tuple[list[SearchHit], DiscoveryReport]:
    hits: list[SearchHit] = []
    seen: set[str] = set()
    report.routes.append("playwright_search")
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        report.discovery_failed = True
        report.stop_reason = "playwright_missing"
        raise RuntimeError(
            "Playwright não instalado. Instale com: "
            "pip install -r requirements-scrapers.txt && playwright install chromium"
        ) from exc

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        try:
            page = browser.new_page()
            page.set_default_timeout(int(timeout * 1000))
            for query in queries:
                link_sets = _playwright_collect_query(
                    scraping=scraping,
                    query=str(query),
                    timeout=timeout,
                    page=page,
                    browser=browser,
                )
                report.query_pages.append(
                    {
                        "query": str(query),
                        "raw_links": len(link_sets.raw),
                        "filtered": len(link_sets.filtered),
                        "in_window": len(link_sets.in_window),
                        "hits": len(link_sets.hits),
                    }
                )
                for hit in link_sets.hits:
                    if hit.url in seen:
                        continue
                    seen.add(hit.url)
                    hits.append(hit)
        finally:
            browser.close()
    if not hits:
        report.stop_reason = "playwright_no_hits"
    else:
        report.stop_reason = "playwright_search"
    report.routes_exhausted = False
    return hits, report


def _playwright_collect_query(
    *,
    scraping: Mapping[str, Any],
    query: str,
    timeout: float,
    page=None,
    browser=None,
) -> _PlaywrightLinkSets:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise RuntimeError(
            "Playwright não instalado. Instale com: "
            "pip install -r requirements-scrapers.txt && playwright install chromium"
        ) from exc

    search_url_template = str(scraping.get("search_url", "")).strip()
    listing_urls = scraping.get("playwright_listing_urls") or []
    if isinstance(listing_urls, str):
        listing_urls = [listing_urls]
    page_param = str(scraping.get("playwright_page_param", "page")).strip() or "page"
    if not search_url_template and not listing_urls:
        return _PlaywrightLinkSets([], [], [], [])

    link_selector = str(scraping.get("link_selector", "a[href]"))
    base_url = str(scraping.get("base_url", "")).strip()
    exclude = tuple(str(item) for item in scraping.get("link_exclude_substrings") or ())
    article_pattern = scraping.get("article_url_pattern")
    pattern = re.compile(str(article_pattern)) if article_pattern else None
    wait_ms = int(scraping.get("playwright_wait_ms", 3000))
    scroll_steps = int(scraping.get("playwright_scroll_steps", 3))
    max_pages = int(scraping.get("playwright_max_pages", 3))
    wait_until = str(scraping.get("playwright_wait_until", "domcontentloaded")).strip()
    since_date = _parse_iso_date(str(scraping.get("playwright_since", "")))
    until_date = _parse_iso_date(str(scraping.get("playwright_until", "")))
    wait_selector = link_selector.split(",")[0].strip()
    query_terms = tuple(
        str(q).strip().lower()
        for q in (scraping.get("playwright_filter_queries") or scraping.get("search_queries") or ())
        if str(q).strip()
    )
    require_query_in_link = bool(scraping.get("playwright_require_query_in_link")) and bool(listing_urls)
    use_row_context = bool(scraping.get("playwright_listing_row_context", True)) and bool(listing_urls)

    raw: list[str] = []
    filtered: list[str] = []
    in_window: list[str] = []
    hits: list[SearchHit] = []
    seen: set[str] = set()

    def collect_from_page(active_page) -> int:
        added = 0
        anchors = active_page.query_selector_all(link_selector)
        for anchor in anchors:
            href = anchor.get_attribute("href")
            if not href:
                continue
            resolved = _resolve_search_result_url(href.strip())
            if not resolved:
                continue
            page_base = (active_page.url or base_url).strip() or base_url
            link = resolved if resolved.startswith("http") else urljoin(page_base, resolved)
            from modules.scrapers.core.http import normalize_fetch_url

            link = normalize_fetch_url(link)
            if _is_low_value_nav_url(link):
                continue
            if link in seen:
                continue
            seen.add(link)
            raw.append(link)
            if any(token in link for token in exclude):
                continue
            if pattern is not None and not pattern.search(link):
                continue
            title = (anchor.inner_text() or "").strip()
            context_text = ""
            if use_row_context:
                try:
                    context_text = anchor.evaluate(
                        """el => {
                        const row = el.closest('tr, li, article, .ms-listviewtable, [role=row]');
                        return row ? row.innerText : '';
                    }"""
                    ) or ""
                except Exception:
                    context_text = ""
            if require_query_in_link and query_terms:
                blob = f"{link} {title} {context_text}".lower()
                if not any(term in blob for term in query_terms):
                    continue
            filtered.append(link)
            strict = _discovery_strict_window(scraping)
            if not _link_in_date_window(
                link, since_date=since_date, until_date=until_date, strict=strict
            ):
                continue
            in_window.append(link)
            item_date = _date_from_article_url(link)
            published = item_date.isoformat() if item_date else ""
            hits.append(SearchHit(url=link, title=title, published=published))
            added += 1
        return added

    def run_on_page(active_page) -> None:
        url_sources: list[str] = []
        if listing_urls:
            url_sources.extend(str(item).strip() for item in listing_urls if str(item).strip())
        elif search_url_template:
            url_sources.append(search_url_template)
        for source_template in url_sources or [""]:
            for page_num in range(1, max_pages + 1):
                if source_template and not listing_urls:
                    search_url = _build_paginated_search_url(
                        source_template, query, page_num, page_param=page_param
                    )
                elif source_template:
                    search_url = (
                        source_template
                        if page_num <= 1
                        else _build_paginated_search_url(
                            source_template, "", page_num, page_param=page_param
                        )
                    )
                else:
                    break
                try:
                    try:
                        active_page.goto(
                            search_url,
                            wait_until=wait_until,
                            timeout=int(timeout * 1000),
                        )
                    except Exception:
                        active_page.goto(
                            search_url,
                            wait_until="domcontentloaded",
                            timeout=int(timeout * 1000),
                        )
                    if page_num == 1 and "globo.com" in search_url:
                        _apply_globo_date_filter(active_page, since_date, until_date)
                    try:
                        active_page.wait_for_selector(wait_selector, timeout=wait_ms)
                    except Exception:
                        active_page.wait_for_timeout(wait_ms)
                    _playwright_scroll(active_page, scroll_steps)
                    added = collect_from_page(active_page)
                except Exception as exc:
                    logger.warning("Falha na busca Playwright %s: %s", search_url, exc)
                    break
                if page_num > 1 and added == 0:
                    break

    if page is not None:
        run_on_page(page)
        return _PlaywrightLinkSets(raw, filtered, in_window, hits)

    with sync_playwright() as playwright:
        owns_browser = browser is None
        if owns_browser:
            browser = playwright.chromium.launch(headless=True)
        try:
            active_page = page or browser.new_page()
            active_page.set_default_timeout(int(timeout * 1000))
            run_on_page(active_page)
        finally:
            if owns_browser and browser is not None:
                browser.close()
    return _PlaywrightLinkSets(raw, filtered, in_window, hits)


def _playwright_search(
    *,
    scraping: Mapping[str, Any],
    queries: Iterable[str],
    timeout: float,
) -> list[SearchHit]:
    hits: list[SearchHit] = []
    seen: set[str] = set()
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise RuntimeError(
            "Playwright não instalado. Instale com: "
            "pip install -r requirements-scrapers.txt && playwright install chromium"
        ) from exc

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        try:
            page = browser.new_page()
            page.set_default_timeout(int(timeout * 1000))
            for query in queries:
                link_sets = _playwright_collect_query(
                    scraping=scraping,
                    query=str(query),
                    timeout=timeout,
                    page=page,
                    browser=browser,
                )
                for hit in link_sets.hits:
                    if hit.url in seen:
                        continue
                    seen.add(hit.url)
                    hits.append(hit)
        finally:
            browser.close()
    return hits


def _normalize_sitemap_loc(loc: str, base_url: str) -> str:
    raw = str(loc or "").strip()
    if not raw:
        return ""
    if raw.startswith("http://"):
        raw = "https://" + raw[len("http://") :]
    if raw.startswith("/"):
        return urljoin(base_url, raw)
    return raw


def _sitemap_query(
    *,
    scraping: Mapping[str, Any],
    queries: Iterable[str],
    timeout: float,
) -> list[SearchHit]:
    index_url = str(scraping.get("sitemap_index_url", "")).strip()
    if not index_url:
        return []
    base_url = str(scraping.get("base_url", "")).strip() or index_url
    max_pages = int(scraping.get("sitemap_max_pages", 16))
    require_term_in_url = bool(scraping.get("sitemap_require_term_in_url", True))
    article_pattern = scraping.get("article_url_pattern")
    pattern = re.compile(str(article_pattern)) if article_pattern else None
    exclude = tuple(str(item) for item in scraping.get("link_exclude_substrings") or ())
    since_date = _parse_iso_date(str(scraping.get("sitemap_since", scraping.get("api_after", ""))[:10]))
    until_date = _parse_iso_date(str(scraping.get("sitemap_until", scraping.get("api_before", ""))[:10]))
    query_terms = tuple(str(q).strip().lower() for q in queries if str(q).strip())

    page_urls: list[str] = [index_url]
    if scraping.get("sitemap_paginated_index"):
        page_urls = [index_url] + [
            f"{index_url}?page={n}" for n in range(1, max_pages)
        ]

    hits: list[SearchHit] = []
    seen: set[str] = set()
    for page_url in page_urls:
        try:
            xml_payload = fetch_text(page_url, timeout=timeout)
        except Exception as exc:
            logger.warning("Falha ao buscar sitemap %s: %s", page_url, exc)
            continue
        try:
            root = ET.fromstring(xml_payload.encode("utf-8"))
        except ET.ParseError:
            continue
        tag_urls = root.findall(".//{http://www.sitemaps.org/schemas/sitemap/0.9}url")
        if not tag_urls:
            tag_urls = root.findall("url")
        if not tag_urls:
            continue
        for url_node in tag_urls:
            loc = _normalize_sitemap_loc(url_node.findtext("{http://www.sitemaps.org/schemas/sitemap/0.9}loc") or url_node.findtext("loc") or "", base_url)
            if not loc or loc in seen:
                continue
            if any(token in loc for token in exclude):
                continue
            if pattern is not None and not pattern.search(loc):
                continue
            loc_l = loc.lower()
            if require_term_in_url and query_terms and not any(t in loc_l for t in query_terms):
                continue
            lastmod_raw = (
                url_node.findtext("{http://www.sitemaps.org/schemas/sitemap/0.9}lastmod")
                or url_node.findtext("lastmod")
                or ""
            )
            url_date = _date_from_article_url(loc)
            lastmod_iso = _parse_rss_date(lastmod_raw) if lastmod_raw else ""
            lastmod_date = _parse_iso_date(lastmod_iso) if lastmod_iso else None
            strict = _discovery_strict_window(scraping)
            if not _url_passes_analysis_window(
                loc,
                since_date=since_date,
                until_date=until_date,
                lastmod_date=lastmod_date,
                strict=strict,
            ):
                continue
            seen.add(loc)
            published_iso = url_date.isoformat() if url_date else ""
            hits.append(SearchHit(url=loc, published=published_iso))
    return hits


def _wordpress_api(
    *,
    scraping: Mapping[str, Any],
    queries: Iterable[str],
    timeout: float,
    report: DiscoveryReport,
) -> tuple[list[SearchHit], DiscoveryReport]:
    api_url = str(
        scraping.get(
            "api_url",
            "https://www.infomoney.com.br/wp-json/wp/v2/posts",
        )
    )
    per_page = int(scraping.get("api_per_page", 20))
    max_pages = int(scraping.get("api_max_pages", 3))
    hits: list[SearchHit] = []
    seen: set[str] = set()
    report.routes.append(api_url)
    all_queries_exhausted = True

    for query in queries:
        page = 1
        query_exhausted = False
        prev_ids: list[int] | None = None
        while page <= max_pages:
            params = [
                f"search={quote_plus(str(query))}",
                f"per_page={per_page}",
                f"page={page}",
            ]
            after = str(scraping.get("api_after", "")).strip()
            before = str(scraping.get("api_before", "")).strip()
            if after:
                params.append(f"after={quote_plus(after)}")
            if before:
                params.append(f"before={quote_plus(before)}")
            url = f"{api_url}?{'&'.join(params)}"
            page_meta: dict[str, Any] = {
                "query": str(query),
                "page": page,
                "url": url,
                "http_status": None,
                "results": 0,
                "wp_total": None,
                "wp_total_pages": None,
                "stop": "",
                "error": "",
            }
            try:
                response = fetch_get(
                    url, timeout=timeout, headers={"Accept": "application/json"}
                )
                page_meta["http_status"] = response.status_code
                page_meta["wp_total"] = response.headers.get("X-WP-Total")
                page_meta["wp_total_pages"] = response.headers.get("X-WP-TotalPages")
                payload = response.text
                records = json.loads(payload)
            except Exception as exc:
                err = str(exc)
                page_meta["error"] = err[:240]
                page_meta["stop"] = "fetch_or_parse_error"
                report.query_pages.append(page_meta)
                report.record_page(url=url, route=str(query), status="error", error=err)
                if page == 1:
                    report.discovery_failed = True
                all_queries_exhausted = False
                break
            if not isinstance(records, list):
                page_meta["stop"] = "invalid_json"
                report.query_pages.append(page_meta)
                report.discovery_failed = True
                all_queries_exhausted = False
                break
            if not records:
                page_meta["stop"] = "empty_page"
                report.query_pages.append(page_meta)
                query_exhausted = True
                break

            ids = [int(r.get("id", 0)) for r in records if isinstance(r, Mapping)]
            if prev_ids is not None and ids == prev_ids:
                page_meta["stop"] = "duplicate_page"
                report.query_pages.append(page_meta)
                all_queries_exhausted = False
                break
            prev_ids = ids

            added = 0
            for record in records:
                if not isinstance(record, Mapping):
                    continue
                link = str(record.get("link", "")).strip()
                if not link or link in seen:
                    continue
                seen.add(link)
                title_payload = record.get("title")
                title = ""
                if isinstance(title_payload, Mapping):
                    title = _strip_html(str(title_payload.get("rendered", "")))
                published = str(record.get("date", ""))[:10]
                hits.append(SearchHit(url=link, title=title, published=published))
                added += 1

            page_meta["results"] = len(records)
            page_meta["urls_added"] = added
            total_pages_hdr = page_meta.get("wp_total_pages")
            if total_pages_hdr is not None:
                try:
                    if page >= int(total_pages_hdr):
                        page_meta["stop"] = "last_page_confirmed"
                        report.query_pages.append(page_meta)
                        query_exhausted = True
                        break
                except ValueError:
                    pass
            if len(records) < per_page:
                page_meta["stop"] = "short_page"
                report.query_pages.append(page_meta)
                query_exhausted = True
                break
            page_meta["stop"] = "continue"
            report.query_pages.append(page_meta)
            page += 1

        if page > max_pages and not query_exhausted:
            report.limits_hit.append(f"api_max_pages={max_pages}")
            all_queries_exhausted = False
        if not query_exhausted and page_meta.get("stop") not in {
            "last_page_confirmed",
            "short_page",
            "empty_page",
        }:
            all_queries_exhausted = False

    report.routes_exhausted = all_queries_exhausted and not report.discovery_failed
    report.stop_reason = (
        "wordpress_all_queries_exhausted"
        if report.routes_exhausted
        else report.stop_reason or "wordpress_partial"
    )
    return hits, report


def _drupal_pager_has_next(
    listing_html: str,
    *,
    page_idx: int,
    page_param: str,
) -> bool:
    soup = parse_html(listing_html)
    next_idx = page_idx + 1
    needle = f"{page_param}={next_idx}"
    for anchor in soup.select("a[href]"):
        href = (anchor.get("href") or "").strip()
        if not href:
            continue
        if needle in href or f"{page_param}%3D{next_idx}" in href:
            return True
    rel_next = soup.select_one("link[rel='next'], a[rel='next']")
    if rel_next is not None and rel_next.get("href"):
        return True
    return False


def _drupal_fulltext_route_bases(scraping: Mapping[str, Any]) -> list[str]:
    """Rotas HTTP de busca fulltext — separadas de editorias somente-listagem."""
    explicit = scraping.get("drupal_fulltext_search_bases")
    if explicit:
        raw = explicit if isinstance(explicit, list) else [explicit]
        return [str(item).strip() for item in raw if str(item).strip()]
    if scraping.get("listing_ignore_queries"):
        legacy = scraping.get("drupal_search_bases") or []
        if isinstance(legacy, str):
            legacy = [legacy]
        return [str(item).strip() for item in legacy if str(item).strip()]
    fallback = scraping.get("drupal_search_bases") or scraping.get("listing_urls") or []
    if isinstance(fallback, str):
        fallback = [fallback]
    return [str(item).strip() for item in fallback if str(item).strip()]


def _drupal_parse_settings(html: str) -> dict[str, Any] | None:
    match = re.search(r"jQuery\.extend\(Drupal\.settings,\s*(\{.*?\})\);", html)
    if not match:
        return None
    try:
        data = json.loads(match.group(1))
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def _drupal_views_ajax_collect_page(
    *,
    session: Any,
    site_base: str,
    view_meta: Mapping[str, Any],
    ajax_state: Mapping[str, Any],
    dom_id: str,
    param: str,
    query: str,
    page: int,
    timeout: float,
) -> str:
    payload = {
        "js": "true",
        "ajax_page_state[theme]": ajax_state.get("theme", ""),
        "ajax_page_state[theme_token]": ajax_state.get("theme_token", ""),
        "view_name": view_meta.get("view_name"),
        "view_display_id": view_meta.get("view_display_id"),
        "view_args": "",
        "view_path": view_meta.get("view_path"),
        "view_base_path": view_meta.get("view_base_path"),
        "view_dom_id": dom_id,
        "pager_element": str(view_meta.get("pager_element", 0)),
        param: query,
        "page": str(page),
    }
    ajax_resp = session.post(
        f"{site_base}/views/ajax",
        data=payload,
        timeout=timeout,
        headers={"X-Requested-With": "XMLHttpRequest"},
    )
    ajax_resp.raise_for_status()
    fragment = ajax_resp.text
    try:
        commands = json.loads(fragment)
        if isinstance(commands, list):
            fragments = [
                str(item.get("data", ""))
                for item in commands
                if isinstance(item, dict) and item.get("command") == "insert"
            ]
            fragment = "".join(fragments) or fragment
    except json.JSONDecodeError:
        pass
    return fragment


def _drupal_views_ajax_search_hits(
    *,
    scraping: Mapping[str, Any],
    queries: Iterable[str],
    timeout: float,
    report: DiscoveryReport,
    seen: set[str],
    hits: list[SearchHit],
) -> int:
    """Busca nativa Drupal Views (ultimas_json/search) — complemento ao HTML estático."""
    site_base = str(scraping.get("base_url", "")).rstrip("/")
    if not site_base:
        return 0
    param = str(scraping.get("drupal_search_param", "search_api_fulltext")).strip()
    link_selector = str(scraping.get("link_selector", "a[href*='/noticia/']"))
    pattern = (
        re.compile(str(scraping.get("article_url_pattern")))
        if scraping.get("article_url_pattern")
        else None
    )
    since_date = _parse_iso_date(str(scraping.get("listing_since", ""))[:10])
    until_date = _parse_iso_date(str(scraping.get("listing_until", ""))[:10])
    max_ajax_pages = int(scraping.get("drupal_views_ajax_max_pages", scraping.get("listing_max_pages", 4)))
    added = 0
    import requests as _requests

    for query in queries:
        q = str(query).strip()
        if not q:
            continue
        search_url = f"{site_base}/search?{param}={quote_plus(q)}"
        session = _requests.Session()
        try:
            from modules.scrapers.core.http import DEFAULT_HEADERS

            session.headers.update(dict(DEFAULT_HEADERS))
            bootstrap = session.get(search_url, timeout=timeout)
            bootstrap.raise_for_status()
            settings = _drupal_parse_settings(bootstrap.text)
            if not settings:
                continue
            ajax_views = (settings.get("views") or {}).get("ajaxViews") or {}
            if not ajax_views:
                continue
            ajax_state = settings.get("ajaxPageState") or {}
            for view_key, view_meta in ajax_views.items():
                dom_id = str(view_meta.get("view_dom_id") or "")
                if not dom_id:
                    continue
                view_name = str(view_meta.get("view_name") or view_key)
                route_label = f"views_ajax:{view_name}:{q}"
                for page in range(max_ajax_pages):
                    try:
                        fragment = _drupal_views_ajax_collect_page(
                            session=session,
                            site_base=site_base,
                            view_meta=view_meta,
                            ajax_state=ajax_state,
                            dom_id=dom_id,
                            param=param,
                            query=q,
                            page=page,
                            timeout=timeout,
                        )
                    except Exception as exc:
                        report.record_page(
                            url=f"{site_base}/views/ajax",
                            route=f"{route_label}:page={page}",
                            status="error",
                            error=str(exc)[:200],
                        )
                        break
                    before = len(hits)
                    _html_listing_collect_from_html(
                        fragment,
                        base_url=site_base,
                        link_selector=link_selector,
                        exclude=tuple(
                            str(item) for item in scraping.get("link_exclude_substrings") or ()
                        ),
                        pattern=pattern,
                        query_terms=(),
                        match_in_url_only=False,
                        since_date=since_date,
                        until_date=until_date,
                        seen=seen,
                        hits=hits,
                        strict=_discovery_strict_window(scraping),
                    )
                    delta = len(hits) - before
                    added += delta
                    report.routes.append(route_label)
                    report.record_page(
                        url=search_url,
                        route=f"{route_label}:page={page}",
                        status="ok",
                        urls_added=delta,
                    )
                    has_next = _drupal_pager_has_next(fragment, page_idx=page, page_param="page")
                    if not has_next:
                        if page == 0 and delta == 0:
                            continue
                        break
        except Exception as exc:
            report.record_page(
                url=search_url,
                route=f"views_ajax:{q}",
                status="error",
                error=str(exc)[:200],
            )
    return added


def _drupal_fulltext(
    *,
    scraping: Mapping[str, Any],
    queries: Iterable[str],
    timeout: float,
    report: DiscoveryReport,
) -> tuple[list[SearchHit], DiscoveryReport]:
    bases = _drupal_fulltext_route_bases(scraping)
    param = str(scraping.get("drupal_search_param", "search_api_fulltext")).strip()
    page_param = str(scraping.get("listing_page_param", "pagina")).strip() or "pagina"
    max_pages = int(scraping.get("listing_max_pages", 5))
    base_url = str(scraping.get("base_url", "")).strip()
    link_selector = str(scraping.get("link_selector", "a[href*='/noticia/']"))
    since_date = _parse_iso_date(str(scraping.get("listing_since", ""))[:10])
    until_date = _parse_iso_date(str(scraping.get("listing_until", ""))[:10])
    hits: list[SearchHit] = []
    seen: set[str] = set()
    routes_exhausted = True
    if scraping.get("drupal_views_ajax_search"):
        _drupal_views_ajax_search_hits(
            scraping=scraping,
            queries=queries,
            timeout=timeout,
            report=report,
            seen=seen,
            hits=hits,
        )
    for search_base in bases:
        route = str(search_base).strip()
        if not route:
            continue
        report.routes.append(route)
        for query in queries:
            q = str(query).strip()
            if not q:
                continue
            route_label = f"{route}:{q}"
            prev_fingerprint = ""
            pages_fetched = 0
            query_exhausted = False
            stop_reason = ""
            for page_idx in range(1, max_pages + 1):
                sep = "&" if "?" in route else "?"
                if page_idx == 1:
                    listing_url = f"{route}{sep}{param}={quote_plus(q)}"
                else:
                    listing_url = f"{route}{sep}{param}={quote_plus(q)}&{page_param}={page_idx}"
                pages_fetched = page_idx
                try:
                    listing_html = fetch_text(listing_url, timeout=timeout)
                    http_status = "ok"
                    if scraping.get("drupal_fulltext_playwright"):
                        probe = _html_listing_collect_from_html(
                            listing_html,
                            base_url=base_url or route,
                            link_selector=link_selector,
                            exclude=tuple(
                                str(item) for item in scraping.get("link_exclude_substrings") or ()
                            ),
                            pattern=(
                                re.compile(str(scraping.get("article_url_pattern")))
                                if scraping.get("article_url_pattern")
                                else None
                            ),
                            query_terms=(),
                            match_in_url_only=False,
                            since_date=since_date,
                            until_date=until_date,
                            seen=set(),
                            hits=[],
                            strict=False,
                        )
                        if int(probe.get("links_on_page", 0) or 0) == 0:
                            from modules.scrapers.core.playwright_html import fetch_page_html

                            wait_ms = int(scraping.get("playwright_wait_ms", 2500))
                            wait_sel = str(scraping.get("playwright_wait_selector") or "").strip() or None
                            try:
                                listing_html = fetch_page_html(
                                    listing_url,
                                    timeout=timeout,
                                    wait_ms=wait_ms,
                                    wait_selector=wait_sel,
                                )
                                http_status = "ok_playwright"
                            except Exception:
                                http_status = "ok_static_only"
                except Exception as exc:
                    err = str(exc)
                    report.record_page(
                        url=listing_url, route=route_label, status="error", error=err
                    )
                    report.query_pages.append(
                        {
                            "route": route_label,
                            "page": page_idx,
                            "url": listing_url,
                            "http_status": "error",
                            "error": err[:200],
                            "added": 0,
                            "stop": "network_error",
                        }
                    )
                    routes_exhausted = False
                    stop_reason = "drupal_network_error_after_partial" if hits else "drupal_network_error"
                    break
                hits_before = len(hits)
                stats = _html_listing_collect_from_html(
                    listing_html,
                    base_url=base_url or route,
                    link_selector=link_selector,
                    exclude=tuple(str(item) for item in scraping.get("link_exclude_substrings") or ()),
                    pattern=(
                        re.compile(str(scraping.get("article_url_pattern")))
                        if scraping.get("article_url_pattern")
                        else None
                    ),
                    query_terms=(),
                    match_in_url_only=False,
                    since_date=since_date,
                    until_date=until_date,
                    seen=seen,
                    hits=hits,
                    strict=_discovery_strict_window(scraping),
                )
                added = len(hits) - hits_before
                fingerprint = str(stats.get("page_fingerprint", ""))
                page_entry = {
                    "route": route_label,
                    "page": page_idx,
                    "url": listing_url,
                    "http_status": http_status,
                    "added": added,
                    "links_on_page": stats.get("links_on_page", 0),
                    "skipped_seen": stats.get("skipped_seen", 0),
                    "skipped_window": stats.get("skipped_window", 0),
                    "skipped_pattern": stats.get("skipped_pattern", 0),
                    "page_fingerprint": fingerprint,
                }
                report.record_page(
                    url=listing_url, route=route_label, status="ok", urls_added=added
                )
                if stats.get("links_on_page", 0) == 0:
                    page_entry["stop"] = "empty_page"
                    report.query_pages.append(page_entry)
                    query_exhausted = True
                    stop_reason = "drupal_empty_page"
                    break
                if page_idx > 1 and fingerprint and fingerprint == prev_fingerprint:
                    page_entry["stop"] = "page_repeated"
                    report.query_pages.append(page_entry)
                    stop_reason = "drupal_pagination_ignored"
                    break
                has_next = _drupal_pager_has_next(
                    listing_html, page_idx=page_idx, page_param=page_param
                )
                page_entry["pager_next"] = has_next
                if not has_next and page_idx >= 1:
                    page_entry["stop"] = "last_page_confirmed"
                    report.query_pages.append(page_entry)
                    query_exhausted = True
                    stop_reason = "drupal_last_page_confirmed"
                    break
                report.query_pages.append(page_entry)
                prev_fingerprint = fingerprint
            else:
                if pages_fetched >= max_pages:
                    routes_exhausted = False
                    report.limits_hit.append(f"drupal_max_pages={max_pages}")
                    stop_reason = stop_reason or "drupal_max_pages"
            if not stop_reason and query_exhausted:
                stop_reason = "drupal_query_exhausted"
    non_exhausted_stops = {
        "drupal_max_pages",
        "drupal_network_error",
        "drupal_network_error_after_partial",
        "drupal_pagination_ignored",
    }
    if stop_reason in non_exhausted_stops:
        report.routes_exhausted = False
    elif stop_reason:
        report.routes_exhausted = True
    else:
        report.routes_exhausted = routes_exhausted
    report.stop_reason = stop_reason or (
        "drupal_fulltext_exhausted" if report.routes_exhausted else "drupal_fulltext_cap"
    )
    if scraping.get("drupal_views_ajax_search"):
        _drupal_views_ajax_search_hits(
            scraping=scraping,
            queries=queries,
            timeout=timeout,
            report=report,
            seen=seen,
            hits=hits,
        )
    if not hits and scraping.get("drupal_site_search_fallback"):
        site_base = str(scraping.get("base_url", "")).rstrip("/")
        site_param = str(scraping.get("drupal_site_search_param", "s")).strip() or "s"
        if site_base:
            for query in queries:
                q = str(query).strip()
                if not q:
                    continue
                fallback_url = f"{site_base}/?{site_param}={quote_plus(q)}"
                report.routes.append(f"site_search:{q}")
                try:
                    fallback_html = fetch_text(fallback_url, timeout=timeout)
                except Exception as exc:
                    report.record_page(
                        url=fallback_url,
                        route=f"site_search:{q}",
                        status="error",
                        error=str(exc),
                    )
                    continue
                before_fb = len(hits)
                _html_listing_collect_from_html(
                    fallback_html,
                    base_url=site_base,
                    link_selector=link_selector,
                    exclude=tuple(
                        str(item) for item in scraping.get("link_exclude_substrings") or ()
                    ),
                    pattern=(
                        re.compile(str(scraping.get("article_url_pattern")))
                        if scraping.get("article_url_pattern")
                        else None
                    ),
                    query_terms=tuple(str(x).lower() for x in queries if str(x).strip()),
                    match_in_url_only=bool(scraping.get("listing_match_url_only")),
                    since_date=since_date,
                    until_date=until_date,
                    seen=seen,
                    hits=hits,
                    strict=_discovery_strict_window(scraping),
                )
                report.record_page(
                    url=fallback_url,
                    route=f"site_search:{q}",
                    status="ok",
                    urls_added=len(hits) - before_fb,
                )
    _merge_sitemap_supplement(
        scraping=scraping,
        queries=queries,
        timeout=timeout,
        hits=hits,
        seen=seen,
        report=report,
    )
    _merge_listing_supplement(
        scraping=scraping,
        queries=queries,
        timeout=timeout,
        hits=hits,
        seen=seen,
        report=report,
    )
    _apply_discovery_seed_urls(hits, scraping=scraping, seen=seen)
    return hits, report


def _consolidated_route_urls(scraping: Mapping[str, Any]) -> list[str]:
    """União ordenada de rotas editoriais/documentais sem duplicatas."""
    ordered: list[str] = []
    seen: set[str] = set()
    keys = (
        "documentary_route_listings",
        "route_listings",
        "listing_urls",
        "drupal_search_bases",
    )
    for key in keys:
        raw = scraping.get(key) or []
        if isinstance(raw, str):
            raw = [raw]
        for item in raw:
            url = str(item).strip()
            if url and url not in seen:
                seen.add(url)
                ordered.append(url)
    return ordered


def _merge_listing_supplement(
    *,
    scraping: Mapping[str, Any],
    queries: Iterable[str],
    timeout: float,
    hits: list[SearchHit],
    seen: set[str],
    report: DiscoveryReport,
) -> None:
    """Editorias Drupal: listagem paginada além da busca fulltext."""
    routes = _consolidated_route_urls(scraping)
    if not routes:
        return
    pseudo = dict(scraping)
    pseudo["listing_urls"] = routes
    scraping = pseudo
    if not scraping.get("listing_urls"):
        return
    if scraping.get("listing_playwright"):
        extra = _playwright_listing(scraping=scraping, queries=queries, timeout=timeout)
    else:
        extra, _listing_report = _html_listing(
            scraping=scraping, queries=queries, timeout=timeout
        )
    added = 0
    for hit in extra:
        if hit.url in seen:
            continue
        seen.add(hit.url)
        hits.append(hit)
        added += 1
    report.routes.append("listing_supplement")
    if added:
        report.urls_found = len(hits)


def _merge_sitemap_supplement(
    *,
    scraping: Mapping[str, Any],
    queries: Iterable[str],
    timeout: float,
    hits: list[SearchHit],
    seen: set[str],
    report: DiscoveryReport,
) -> None:
    """Anexa URLs do sitemap quando configurado (comum em portais Drupal)."""
    if not scraping.get("sitemap_supplement"):
        return
    since_date = _parse_iso_date(str(scraping.get("listing_since", scraping.get("sitemap_since", ""))[:10]))
    until_date = _parse_iso_date(str(scraping.get("listing_until", scraping.get("sitemap_until", ""))[:10]))
    extra = _sitemap_query(scraping=scraping, queries=queries, timeout=timeout)
    added = 0
    strict = _discovery_strict_window(scraping)
    for hit in extra:
        if hit.url in seen:
            continue
        item_date = _date_from_article_url(hit.url) or _parse_iso_date((hit.published or "")[:10])
        lastmod_date = item_date if item_date else _parse_iso_date((hit.published or "")[:10])
        if not _url_passes_analysis_window(
            hit.url,
            since_date=since_date,
            until_date=until_date,
            lastmod_date=lastmod_date,
            strict=strict,
        ):
            continue
        seen.add(hit.url)
        hits.append(hit)
        added += 1
    report.routes.append("sitemap_supplement")
    if added:
        report.urls_found = len(hits)


def _rss_feed(
    *,
    scraping: Mapping[str, Any],
    queries: Iterable[str],
    timeout: float,
) -> list[SearchHit]:
    feed_url = str(scraping.get("rss_url", "")).strip()
    if not feed_url:
        return []

    try:
        xml_payload = fetch_text(feed_url, timeout=timeout)
    except Exception as exc:
        logger.warning("Falha ao buscar feed RSS %s: %s", feed_url, exc)
        return []
    root = ET.fromstring(xml_payload.encode("utf-8"))
    channel = root.find("channel")
    if channel is None:
        channel = root

    query_terms = tuple(str(item).strip().lower() for item in queries if str(item).strip())
    article_pattern = scraping.get("article_url_pattern")
    pattern = re.compile(str(article_pattern)) if article_pattern else None
    exclude = tuple(str(item) for item in scraping.get("link_exclude_substrings") or ())
    since_date = _parse_iso_date(str(scraping.get("rss_since", "")))
    until_date = _parse_iso_date(str(scraping.get("rss_until", "")))

    hits: list[SearchHit] = []
    seen: set[str] = set()
    for item in channel.findall("item"):
        link = (item.findtext("link") or "").strip()
        if not link or link in seen:
            continue
        if any(token in link for token in exclude):
            continue
        if pattern is not None and not pattern.search(link):
            continue

        title = _strip_html(item.findtext("title") or "")
        description = _strip_html(item.findtext("description") or "")
        content = _strip_html(item.findtext("{http://purl.org/rss/1.0/modules/content/}encoded") or "")
        haystack = f"{title} {description} {content}".lower()
        if query_terms and not any(term in haystack for term in query_terms):
            continue

        published = _parse_rss_date(item.findtext("pubDate") or "")
        if since_date and published:
            item_date = _parse_iso_date(published)
            if item_date is not None and item_date < since_date:
                break
        if until_date and published:
            item_date = _parse_iso_date(published)
            if item_date is not None and item_date > until_date:
                continue
        seen.add(link)
        hits.append(SearchHit(url=link, title=title, published=published))
    return hits


def _html_listing(
    *,
    scraping: Mapping[str, Any],
    queries: Iterable[str],
    timeout: float,
) -> tuple[list[SearchHit], DiscoveryReport]:
    query_tuple = tuple(str(q) for q in queries if str(q).strip())
    report = DiscoveryReport(strategy="listing_crawl", queries=query_tuple)
    list_urls = scraping.get("listing_urls") or scraping.get("list_urls") or []
    if isinstance(list_urls, str):
        list_urls = [list_urls]
    listing_max_pages = max(1, int(scraping.get("listing_max_pages", 1)))
    page_param = str(scraping.get("listing_page_param", "page")).strip() or "page"
    base_url = str(scraping.get("base_url", "")).strip()
    link_selector = str(scraping.get("link_selector", "a[href*='/noticia/']"))
    exclude = tuple(str(item) for item in scraping.get("link_exclude_substrings") or ())
    article_pattern = scraping.get("article_url_pattern")
    pattern = re.compile(str(article_pattern)) if article_pattern else None
    since_date = _parse_iso_date(str(scraping.get("listing_since", scraping.get("api_after", ""))[:10]))
    until_date = _parse_iso_date(str(scraping.get("listing_until", scraping.get("api_before", ""))[:10]))
    query_terms = tuple(str(q).strip().lower() for q in queries if str(q).strip())
    if scraping.get("listing_ignore_queries"):
        query_terms = ()
    match_in_url_only = bool(scraping.get("listing_match_url_only", False))

    hits: list[SearchHit] = []
    seen: set[str] = set()
    pages_fetched = 0
    stopped_no_progress = False
    for list_url in list_urls:
        route = str(list_url).strip()
        if not route:
            continue
        report.routes.append(route)
        page_urls: list[str] = []
        for page_idx in range(1, listing_max_pages + 1):
            root = route
            if page_idx == 1:
                page_urls.append(root)
            else:
                sep = "&" if "?" in root else "?"
                page_urls.append(f"{root}{sep}{page_param}={page_idx}")
        prev_page_fingerprint: str | None = None
        for page_idx, listing_page_url in enumerate(page_urls, start=1):
            try:
                listing_html = fetch_text(listing_page_url, timeout=timeout)
                pages_fetched += 1
                hits_before = len(hits)
                page_stats = _html_listing_collect_from_html(
                    listing_html,
                    base_url=base_url or route,
                    link_selector=link_selector,
                    exclude=exclude,
                    pattern=pattern,
                    query_terms=query_terms,
                    match_in_url_only=match_in_url_only,
                    since_date=since_date,
                    until_date=until_date,
                    seen=seen,
                    hits=hits,
                    strict=_discovery_strict_window(scraping),
                )
                added = len(hits) - hits_before
                page_fp = str(page_stats.get("page_fingerprint") or "")
                report.record_page(
                    url=listing_page_url,
                    route=route,
                    status="ok",
                    urls_added=added,
                )
            except Exception as exc:
                logger.warning("Falha ao listar %s: %s", listing_page_url, exc)
                pages_fetched += 1
                report.record_page(
                    url=listing_page_url,
                    route=route,
                    status="error",
                    urls_added=0,
                    error=str(exc),
                )
                continue
            if (
                page_idx > 1
                and page_fp
                and prev_page_fingerprint
                and page_fp == prev_page_fingerprint
            ):
                stopped_no_progress = True
                break
            if page_fp:
                prev_page_fingerprint = page_fp
    if scraping.get("sitemap_supplement"):
        _merge_sitemap_supplement(
            scraping=scraping,
            queries=queries,
            timeout=timeout,
            hits=hits,
            seen=seen,
            report=report,
        )
    finalize_discovery_report(
        report,
        hits,
        listing_max_pages=listing_max_pages if listing_max_pages > 1 else None,
        pages_fetched=pages_fetched,
        stopped_no_progress=stopped_no_progress,
    )
    return hits, report


def _html_listing_collect_from_html(
    listing_html: str,
    *,
    base_url: str,
    link_selector: str,
    exclude: tuple[str, ...],
    pattern: re.Pattern[str] | None,
    query_terms: tuple[str, ...],
    match_in_url_only: bool,
    since_date: date | None,
    until_date: date | None,
    seen: set[str],
    hits: list[SearchHit],
    strict: bool = False,
) -> dict[str, int | str]:
    soup = parse_html(listing_html)
    links_on_page = 0
    skipped_seen = 0
    skipped_window = 0
    skipped_pattern = 0
    skipped_exclude = 0
    skipped_query = 0
    added = 0
    page_urls: list[str] = []
    for anchor in soup.select(link_selector):
        href = anchor.get("href")
        if not href:
            continue
        links_on_page += 1
        link = href.strip()
        if not link.startswith("http"):
            link = urljoin(base_url, link)
        if _is_low_value_nav_url(link):
            skipped_exclude += 1
            continue
        page_urls.append(link)
        if link in seen:
            skipped_seen += 1
            continue
        if any(token in link for token in exclude):
            skipped_exclude += 1
            continue
        if pattern is not None and not pattern.search(link):
            skipped_pattern += 1
            continue
        title = (anchor.get_text(" ", strip=True) or "").lower()
        link_l = link.lower()
        if query_terms:
            in_url = any(t in link_l for t in query_terms)
            in_title = any(t in title for t in query_terms)
            if match_in_url_only and not in_url:
                skipped_query += 1
                continue
            if not match_in_url_only and not (in_url or in_title):
                skipped_query += 1
                continue
        item_date = _date_from_article_url(link)
        if item_date is None and strict and (since_date or until_date):
            skipped_window += 1
            continue
        if item_date and since_date and item_date < since_date:
            skipped_window += 1
            continue
        if item_date and until_date and item_date > until_date:
            skipped_window += 1
            continue
        seen.add(link)
        added += 1
        published = item_date.isoformat() if item_date else ""
        hits.append(SearchHit(url=link, title=anchor.get_text(" ", strip=True), published=published))
    fingerprint = ""
    if page_urls:
        fingerprint = hashlib.sha256("|".join(sorted(set(page_urls))).encode()).hexdigest()[:16]
    return {
        "added": added,
        "links_on_page": links_on_page,
        "skipped_seen": skipped_seen,
        "skipped_window": skipped_window,
        "skipped_pattern": skipped_pattern,
        "skipped_exclude": skipped_exclude,
        "skipped_query": skipped_query,
        "page_fingerprint": fingerprint,
    }


_SABESP_CMS_DEFAULT_CHANNELS: tuple[dict[str, str], ...] = (
    {"endpoint": "news", "page_path": "/a-sabesp/central-noticias/noticias"},
    {"endpoint": "notices", "page_path": "/a-sabesp/central-noticias/utilidade-publica"},
)


def sabesp_cms_item_date(raw: str) -> tuple[str, str]:
    """Data civil (São Paulo) e precisão a partir do campo ``date`` da API CMS.

    ``T00:00:00Z`` é tratado como data sem horário (precisão diária, sem conversão
    de fuso); demais horários UTC são convertidos para America/Sao_Paulo.
    """
    from zoneinfo import ZoneInfo

    text = str(raw or "").strip()
    if not text:
        return "", "unknown"
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return "", "unknown"
    if parsed.tzinfo is None:
        return parsed.date().isoformat(), "day"
    if (parsed.hour, parsed.minute, parsed.second) == (0, 0, 0):
        return parsed.date().isoformat(), "day"
    return parsed.astimezone(ZoneInfo("America/Sao_Paulo")).date().isoformat(), "datetime"


def _sabesp_cms_api(
    *,
    scraping: Mapping[str, Any],
    since: str,
    until: str,
    timeout: float,
    report: DiscoveryReport,
) -> tuple[list[SearchHit], DiscoveryReport]:
    """API pública do CMS do portal (mesma usada pela listagem renderizada)."""
    api_base = str(scraping.get("cms_api_base", "")).rstrip("/")
    site_base = str(scraping.get("base_url", "")).rstrip("/")
    channels = scraping.get("cms_api_channels") or _SABESP_CMS_DEFAULT_CHANNELS
    per_page = max(1, int(scraping.get("cms_api_per_page", 50)))
    max_pages = max(1, int(scraping.get("cms_api_max_pages", 40)))
    since_d = _parse_iso_date(since[:10]) if since else None
    until_d = _parse_iso_date(until[:10]) if until else None
    if not api_base or since_d is None or until_d is None:
        report.discovery_failed = True
        report.stop_reason = "cms_api_config_or_window_missing"
        return [], report
    headers = {
        "Accept": "application/json",
        "Origin": site_base or "https://www.sabesp.com.br",
        "Referer": f"{site_base or 'https://www.sabesp.com.br'}/",
    }
    start_param = since_d.strftime("%d-%m-%Y")
    end_param = until_d.strftime("%d-%m-%Y")
    hits: list[SearchHit] = []
    seen: set[str] = set()
    all_exhausted = True
    for channel in channels:
        endpoint = str(channel.get("endpoint") or "").strip("/")
        page_path = str(channel.get("page_path") or "").rstrip("/")
        if not endpoint or not page_path:
            continue
        route = f"{api_base}/{endpoint}"
        report.routes.append(route)
        total_items: int | None = None
        total_pages: int | None = None
        listed = 0
        prev_fp = ""
        channel_exhausted = False
        for page in range(1, max_pages + 1):
            url = (
                f"{route}?page={page}&perPage={per_page}&order=DESC"
                f"&startDate={start_param}&endDate={end_param}"
            )
            try:
                payload = json.loads(fetch_text(url, timeout=timeout, headers=headers))
            except Exception as exc:  # noqa: BLE001 — erro registrado no relatório
                report.record_page(url=url, route=endpoint, status="error", error=str(exc))
                break
            if not isinstance(payload, dict) or not isinstance(payload.get("items"), list):
                report.record_page(
                    url=url, route=endpoint, status="error", error="cms_api_payload_not_paginated"
                )
                break
            items = [i for i in payload["items"] if isinstance(i, dict)]
            total_items = int(payload.get("totalItems") or 0)
            total_pages = max(1, int(payload.get("totalPages") or 1))
            fp = hashlib.sha256(
                "|".join(str(i.get("id") or "") for i in items).encode()
            ).hexdigest()[:16]
            if page > 1 and items and fp == prev_fp:
                report.record_page(url=url, route=endpoint, status="repeated_page")
                report.limits_hit.append(f"cms_api_repeated_page:{endpoint}")
                break
            prev_fp = fp
            added = 0
            for item in items:
                slug = str(item.get("id") or "").strip()
                if not slug:
                    continue
                published, _precision = sabesp_cms_item_date(str(item.get("date") or ""))
                if published:
                    pub_d = _parse_iso_date(published)
                    if pub_d is not None and (pub_d < since_d or pub_d > until_d):
                        report.urls_filtered_out += 1
                        continue
                link = f"{site_base}{page_path}/{slug}"
                listed += 1
                if link in seen:
                    report.urls_duplicate_skipped += 1
                    continue
                seen.add(link)
                added += 1
                hits.append(
                    SearchHit(url=link, title=str(item.get("title") or ""), published=published)
                )
            report.record_page(url=url, route=endpoint, urls_added=added)
            if page >= total_pages or not items:
                channel_exhausted = True
                break
        else:
            report.limits_hit.append(f"cms_api_max_pages={max_pages}:{endpoint}")
        report.query_pages.append(
            {
                "endpoint": endpoint,
                "total_items": total_items,
                "total_pages": total_pages,
                "listed_in_window": listed,
                "exhausted": channel_exhausted,
            }
        )
        all_exhausted = all_exhausted and channel_exhausted
    report.routes_exhausted = all_exhausted and not report.http_errors
    report.stop_reason = (
        "cms_api_pages_exhausted" if report.routes_exhausted else "cms_api_incomplete"
    )
    if report.http_errors and not hits:
        report.discovery_failed = True
    return hits, report


def _playwright_listing(
    *,
    scraping: Mapping[str, Any],
    queries: Iterable[str],
    timeout: float,
) -> list[SearchHit]:
    from modules.scrapers.core.playwright_html import fetch_page_html

    pseudo = dict(scraping)
    pseudo["search_strategy"] = "html_listing"
    list_urls = pseudo.get("listing_urls") or pseudo.get("list_urls") or []
    if isinstance(list_urls, str):
        list_urls = [list_urls]
    wait_ms = int(pseudo.get("playwright_wait_ms", 2500))
    hits: list[SearchHit] = []
    seen: set[str] = set()
    link_selector = str(pseudo.get("link_selector", "a[href]"))
    exclude = tuple(str(item) for item in pseudo.get("link_exclude_substrings") or ())
    article_pattern = pseudo.get("article_url_pattern")
    pattern = re.compile(str(article_pattern)) if article_pattern else None
    since_date = _parse_iso_date(str(pseudo.get("listing_since", pseudo.get("api_after", ""))[:10]))
    until_date = _parse_iso_date(str(pseudo.get("listing_until", pseudo.get("api_before", ""))[:10]))
    query_terms = tuple(str(q).strip().lower() for q in queries if str(q).strip())
    if pseudo.get("listing_ignore_queries"):
        query_terms = ()
    match_in_url_only = bool(pseudo.get("listing_match_url_only", False))
    base_url = str(pseudo.get("base_url", "")).strip()
    listing_end_slugs = tuple(
        str(s).strip("/")
        for s in (pseudo.get("listing_exclude_index_slugs") or ("noticias", "utilidade-publica"))
    )
    listing_max_pages = max(1, int(pseudo.get("listing_max_pages", 1)))
    page_param = str(pseudo.get("listing_page_param", "page")).strip() or "page"

    for list_url in list_urls:
        route = str(list_url).strip()
        if not route:
            continue
        page_urls: list[str] = []
        for page_idx in range(1, listing_max_pages + 1):
            if page_idx == 1:
                page_urls.append(route)
            else:
                sep = "&" if "?" in route else "?"
                page_urls.append(f"{route}{sep}{page_param}={page_idx}")
        prev_page_fingerprint: str | None = None
        for page_idx, listing_page_url in enumerate(page_urls, start=1):
            try:
                listing_html = fetch_page_html(listing_page_url, timeout=timeout, wait_ms=wait_ms)
            except Exception as exc:
                logger.warning("Falha playwright listing %s: %s", listing_page_url, exc)
                continue
            soup = parse_html(listing_html)
            raw_urls: list[str] = []
            for anchor in soup.select(link_selector):
                href = anchor.get("href")
                if not href:
                    continue
                link = href.strip()
                if not link.startswith("http"):
                    link = urljoin(base_url or route, link)
                raw_urls.append(link)
            page_fp = ""
            if raw_urls:
                page_fp = hashlib.sha256(
                    "|".join(sorted(set(raw_urls))).encode()
                ).hexdigest()[:16]
            hits_before_page = len(hits)
            for anchor in soup.select(link_selector):
                href = anchor.get("href")
                if not href:
                    continue
                link = href.strip()
                if not link.startswith("http"):
                    link = urljoin(base_url or route, link)
                slug = link.rstrip("/").split("/")[-1]
                if slug in listing_end_slugs:
                    continue
                if link in seen:
                    continue
                if any(token in link for token in exclude):
                    continue
                if pattern is not None and not pattern.search(link):
                    continue
                title_raw = anchor.get_text(" ", strip=True)
                title = title_raw.lower()
                link_l = link.lower()
                if query_terms:
                    in_url = any(t in link_l for t in query_terms)
                    in_title = any(t in title for t in query_terms)
                    if match_in_url_only and not in_url:
                        continue
                    if not match_in_url_only and not (in_url or in_title):
                        continue
                item_date = _date_from_article_url(link)
                if not pseudo.get("listing_skip_url_date_filter"):
                    if item_date and since_date and item_date < since_date:
                        continue
                    if item_date and until_date and item_date > until_date:
                        continue
                seen.add(link)
                published = item_date.isoformat() if item_date else ""
                hits.append(SearchHit(url=link, title=title_raw, published=published))
            if (
                page_idx > 1
                and page_fp
                and prev_page_fingerprint
                and page_fp == prev_page_fingerprint
            ):
                break
            if page_fp:
                prev_page_fingerprint = page_fp
    return hits


def _html_search(
    *,
    scraping: Mapping[str, Any],
    queries: Iterable[str],
    timeout: float,
) -> list[SearchHit]:
    search_url_template = str(scraping.get("search_url", "")).strip()
    if not search_url_template:
        return []

    base_url = str(scraping.get("base_url", "")).strip()
    link_selector = str(scraping.get("link_selector", "a[href]"))
    exclude = tuple(str(item) for item in scraping.get("link_exclude_substrings") or ())
    article_pattern = scraping.get("article_url_pattern")
    pattern = re.compile(str(article_pattern)) if article_pattern else None

    hits: list[SearchHit] = []
    seen: set[str] = set()
    for query in queries:
        search_url = search_url_template.format(query=quote_plus(str(query)))
        try:
            search_html = fetch_text(search_url, timeout=timeout)
        except Exception as exc:
            logger.warning("Falha na busca HTML %s: %s", search_url, exc)
            continue
        soup = parse_html(search_html)
        for link in extract_links(
            soup,
            base_url=base_url,
            selector=link_selector,
            exclude_substrings=exclude,
        ):
            if link in seen:
                continue
            if pattern is not None and not pattern.search(link):
                continue
            seen.add(link)
            item_date = _date_from_article_url(link)
            published = item_date.isoformat() if item_date else ""
            hits.append(SearchHit(url=link, published=published))
    return hits


def _parse_rss_date(value: str) -> str:
    raw = str(value or "").strip()
    if not raw:
        return ""
    try:
        return parsedate_to_datetime(raw).strftime("%Y-%m-%d")
    except (TypeError, ValueError, OverflowError):
        match = re.search(r"(\d{4}-\d{2}-\d{2})", raw)
        if match:
            return match.group(1)
    return ""


def _strip_html(value: str) -> str:
    unescaped = html.unescape(str(value or ""))
    without_tags = re.sub(r"<[^>]+>", " ", unescaped)
    return re.sub(r"\s+", " ", without_tags).strip()


def _parse_iso_date(value: str) -> date | None:
    raw = str(value or "").strip()[:10]
    if not raw:
        return None
    try:
        return datetime.strptime(raw, "%Y-%m-%d").date()
    except ValueError:
        return None
