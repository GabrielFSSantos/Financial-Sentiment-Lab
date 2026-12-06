"""Scraper genérico configurável por YAML."""

from __future__ import annotations

import hashlib
import re
from datetime import datetime
from typing import Any, Mapping

from modules.scrapers.config.loader import ScrapersConfiguration, SiteConfiguration
from modules.scrapers.core.html import extract_paragraphs, extract_title, parse_date, parse_html
from modules.scrapers.core.http import fetch_text, sleep
from modules.scrapers.core.search import SearchHit, discover_links_with_report
from modules.scrapers.pipeline.state import is_url_seen
from modules.scrapers.schema.entities import PENDING_COMPANY, resolve_entity_runtime
from modules.scrapers.schema.outcomes import ScrapeAttempt, ScrapeOutcome, ScrapeRunMeta
from modules.datasets.corpus_quality import passes_strict_corpus_gate
from modules.scrapers.schema.csv import normalize_url


class SiteScraper:
    """Busca links, baixa artigos e monta registros do corpus."""

    def __init__(
        self,
        configuration: ScrapersConfiguration,
        site: SiteConfiguration,
    ) -> None:
        self.configuration = configuration
        self.site = site
        self.defaults = configuration.defaults
        self.scraping: Mapping[str, Any] = site.scraping
        self._entity_runtime = resolve_entity_runtime(self.defaults)
        self.last_run_meta: ScrapeRunMeta | None = None

    def scrape(
        self,
        *,
        since: str,
        until: str,
        state: Mapping[str, Any] | None = None,
    ) -> list[dict[str, str]]:
        max_articles = int(self.defaults.get("max_articles_per_site", 50))
        delay = float(self.defaults.get("delay_seconds", 2.0))
        timeout = float(self.defaults.get("request_timeout", 30.0))
        min_chars = int(
            self.scraping.get("min_article_chars")
            or self.defaults.get("min_article_chars", 40)
        )
        collection_mode = str(self.defaults.get("collection_mode", "strict")).strip().lower()

        since_date = datetime.strptime(since, "%Y-%m-%d").date()
        until_date = datetime.strptime(until, "%Y-%m-%d").date()
        queries = tuple(self.scraping.get("search_queries") or ())
        if not queries:
            queries = ("saneamento",)
        strategy = str(self.scraping.get("search_strategy", "html"))

        hits, discovery_report = discover_links_with_report(
            strategy=strategy,
            scraping=self.scraping,
            queries=queries,
            timeout=timeout,
            since=since,
            until=until,
        )
        discovery_dict = discovery_report.to_dict()

        records: list[dict[str, str]] = []
        url_attempts: list[ScrapeAttempt] = []
        seen_urls: set[str] = set()
        max_misses = int(self.defaults.get("max_fetch_misses", 25))
        misses = 0
        hits_seen = 0
        stop_outcome = ScrapeOutcome.ELIGIBLE
        stop_detail = "completed"
        search_query_label = " | ".join(queries) if queries else ""
        for hit in hits:
            hits_seen += 1
            if len(records) >= max_articles:
                stop_outcome = ScrapeOutcome.LIMIT_ARTICLES_REACHED
                stop_detail = f"max_articles_per_site={max_articles}"
                break
            record, miss_kind = self._fetch_article(
                hit,
                since_date=since_date,
                until_date=until_date,
                timeout=timeout,
                delay=delay,
                min_chars=min_chars,
                seen_urls=seen_urls,
                state=state,
                collection_mode=collection_mode,
                url_attempts=url_attempts,
                search_query_label=search_query_label,
            )
            if record is not None:
                records.append(record)
                misses = 0
                continue
            if miss_kind == "operational":
                misses += 1
                if misses >= max_misses:
                    stop_outcome = ScrapeOutcome.LIMIT_FETCH_MISSES
                    stop_detail = f"max_fetch_misses={max_misses}"
                    break
        from collections import Counter

        outcome_counts = Counter(a.outcome.value for a in url_attempts)
        last_by_url: dict[str, ScrapeOutcome] = {}
        for att in url_attempts:
            last_by_url[att.url] = att.outcome
        rejected_outcomes = {
            ScrapeOutcome.ENTITY_NOT_FOUND,
            ScrapeOutcome.ENTITY_NOT_SUBSTANTIVE,
            ScrapeOutcome.QUALITY_REJECTED,
            ScrapeOutcome.DATE_OUT_OF_SCOPE,
            ScrapeOutcome.DUPLICATE,
            ScrapeOutcome.LISTING_CARD,
        }
        rejected_urls = sum(
            1 for outcome in last_by_url.values() if outcome in rejected_outcomes
        )
        eligible_n = len(records)
        unresolved = max(0, hits_seen - eligible_n - rejected_urls)
        recovery_summary = {
            "urls_discovered": hits_seen,
            "urls_eligible": eligible_n,
            "urls_rejected_justified": rejected_urls,
            "urls_unresolved": unresolved,
            "attempt_events": len(url_attempts),
        }
        self.last_run_meta = ScrapeRunMeta(
            site_key=self.site.key,
            outcome=stop_outcome,
            detail=stop_detail,
            hits_seen=hits_seen,
            records_eligible=eligible_n,
            discovery=discovery_dict,
            url_outcomes=dict(outcome_counts),
            recovery_summary=recovery_summary,
        )
        attempts_log = self.defaults.get("url_attempts_log")
        if attempts_log and url_attempts:
            from modules.scrapers.schema.outcomes import append_url_attempts
            from pathlib import Path

            append_url_attempts(Path(str(attempts_log)), url_attempts)
        return records

    def _fetch_article(
        self,
        hit: SearchHit,
        *,
        since_date,
        until_date,
        timeout: float,
        delay: float,
        min_chars: int,
        seen_urls: set[str],
        state: Mapping[str, Any] | None,
        collection_mode: str,
        url_attempts: list[ScrapeAttempt] | None = None,
        prefetched_html: str | None = None,
        search_query_label: str = "",
    ) -> tuple[dict[str, str] | None, str]:
        article_url = hit.url.strip()
        normalized = normalize_url(article_url)
        def _log(outcome: ScrapeOutcome, detail: str, record_id: str | None = None) -> None:
            if url_attempts is None:
                return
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

        body_selector = str(
            self.scraping.get(
                "body_selector",
                "article p, .content-text__container p, .mc-article-body p",
            )
        )
        fonte = str(self.scraping.get("fonte") or self.site.display_name or self.site.key)

        try:
            article_html = prefetched_html if prefetched_html is not None else fetch_text(article_url, timeout=timeout)
        except Exception as exc:
            _log(ScrapeOutcome.FETCH_ERROR, str(exc)[:240])
            return None, "operational"
        sleep(delay)

        soup = parse_html(article_html)
        title = extract_title(soup) or hit.title
        body = extract_paragraphs(soup, body_selector)
        combined = f"{title} {body}".strip()
        if len(combined) < min_chars:
            outcome = (
                ScrapeOutcome.TITLE_ONLY
                if title and len(title.strip()) >= min_chars and not body.strip()
                else ScrapeOutcome.BODY_MISSING
            )
            _log(outcome, f"min_chars={min_chars} len={len(combined)}")
            return None, "reject"
        if not passes_strict_corpus_gate(title, body, url=article_url):
            _log(ScrapeOutcome.QUALITY_REJECTED, "strict_corpus_gate")
            return None, "reject"

        matches = self._entity_runtime.match_entities(combined)
        if not matches:
            if collection_mode != "broad" or not self._entity_runtime.matches_sector_keywords(
                combined
            ):
                _log(ScrapeOutcome.ENTITY_NOT_FOUND, "no_entity_match")
                return None, "reject"
            empresa = PENDING_COMPANY
            setor = str(self.defaults.get("sector_id", "Saneamento"))
            ticker = ""
        else:
            entity = matches[0]
            empresa = entity.company
            setor = entity.sector
            ticker = entity.ticker

        parsed_date = self._extract_date(soup, article_url, until_date) or hit.published or ""
        if not parsed_date:
            _log(ScrapeOutcome.DATE_UNRESOLVED, "date_missing")
            return None, "reject"

        article_date = datetime.strptime(parsed_date, "%Y-%m-%d").date()
        if article_date < since_date or article_date > until_date:
            _log(
                ScrapeOutcome.DATE_OUT_OF_SCOPE,
                f"{parsed_date} not in [{since_date},{until_date}]",
            )
            return None, "reject"

        body_text = (body or "").strip()
        if collection_mode == "strict" and not body_text:
            _log(ScrapeOutcome.BODY_MISSING, "strict_requires_body")
            return None, "reject"
        if not body_text and collection_mode != "broad":
            _log(ScrapeOutcome.BODY_MISSING, "empty_body")
            return None, "reject"

        digest = hashlib.sha256(normalized.encode()).hexdigest()[:12]
        record_id = f"{self.site.key}_{digest}"
        _log(ScrapeOutcome.ELIGIBLE, "accepted", record_id=record_id)
        return {
            "id": record_id,
            "data": parsed_date,
            "empresa": empresa,
            "setor": setor,
            "ticker": ticker,
            "titulo": (title or "").strip(),
            "noticia": body_text if body_text else combined,
            "fonte": fonte,
            "url": article_url,
        }, "ok"

    def _extract_date(self, soup, article_url: str, until_date) -> str:
        date_node = soup.select_one("time[datetime], meta[property='article:published_time']")
        raw_date = ""
        if date_node is not None:
            raw_date = str(
                date_node.get("datetime")
                or date_node.get("content")
                or date_node.get_text(" ", strip=True)
            )
        parsed_date = parse_date(raw_date)
        if not parsed_date:
            match = re.search(r"/(\d{4}/\d{2}/\d{2})/", article_url)
            if match:
                parsed_date = match.group(1).replace("/", "-")
        if not parsed_date:
            return ""
        return parsed_date
