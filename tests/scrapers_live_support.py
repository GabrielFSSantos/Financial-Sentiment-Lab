"""Helpers compartilhados para testes live de scrapers (campanha Sabesp)."""

from __future__ import annotations

import os
import re
import uuid
from datetime import date, datetime
from pathlib import Path
from urllib.parse import urlparse

import yaml

from modules.scrapers.campaign.loader import apply_campaign_to_overlay, load_campaign
from modules.scrapers.config.loader import ScrapersConfiguration, SiteConfiguration, load_scrapers_configuration
from modules.scrapers.pipeline.runner import import_scraper
from modules.scrapers.schema.entities import PENDING_COMPANY, resolve_entity_runtime

EXPANSION_CONFIG = "configs/scrapers_expansion.yaml"
CAMPAIGN_CONFIG = "configs/campaigns/sabesp_expansao_2026/campaign.yaml"


def campaign_scrapers_configuration(
    project_root: Path, *, site_key: str | None = None, allow_discovery_seeds: bool = False
) -> ScrapersConfiguration:
    campaign = load_campaign(project_root / CAMPAIGN_CONFIG)
    overlay = yaml.safe_load((project_root / EXPANSION_CONFIG).read_text(encoding="utf-8"))
    overlay = apply_campaign_to_overlay(overlay, campaign)
    if not allow_discovery_seeds and os.environ.get("SCRAPERS_ALLOW_DISCOVERY_SEEDS", "").strip() not in {
        "1",
        "true",
        "yes",
    }:
        sites = overlay.get("sites") or {}
        for spec in sites.values():
            if not isinstance(spec, dict):
                continue
            scraping = spec.get("scraping") or {}
            if isinstance(scraping, dict):
                scraping.pop("discovery_seed_urls", None)
                scraping.pop("enable_discovery_seed_urls", None)
    tmp_dir = project_root / "outputs" / "_pytest_live"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    tmp = tmp_dir / f"overlay_{site_key or 'all'}_{uuid.uuid4().hex[:10]}.yaml"
    tmp.write_text(yaml.dump(overlay, allow_unicode=True), encoding="utf-8")
    return load_scrapers_configuration(project_root=project_root, config_path=tmp)


def make_site_scraper(configuration: ScrapersConfiguration, site: SiteConfiguration):
    scraper_cls = import_scraper(site.adapter)
    return scraper_cls(configuration, site)


def _record_field(sample: object, key: str) -> str:
    if hasattr(sample, "get"):
        return str(sample.get(key) or "").strip()
    return str(getattr(sample, key, "") or "").strip()


def _valid_http_url(url: str) -> bool:
    parsed = urlparse(url)
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


def _url_matches_sentinel(url: str, sentinel: str) -> bool:
    """Compara identidade de path (evita aprovar por substring superficial)."""
    needle = sentinel.strip().lower()
    if not needle:
        return True
    if "://" in needle:
        sentinel_path = urlparse(needle).path.strip("/")
    else:
        sentinel_path = needle.strip("/")
    path = urlparse(url.lower()).path.strip("/")
    if not sentinel_path:
        return True
    return path == sentinel_path or path.endswith(f"/{sentinel_path}") or path.endswith(sentinel_path)


def _validate_positive_record(
    sample: object,
    *,
    site_key: str,
    since_d: date,
    until_d: date,
    min_body_chars: int,
    require_entity: bool,
    entity_runtime,
    sentinel_url_substring: str | None,
) -> None:
    url = _record_field(sample, "url")
    title = _record_field(sample, "titulo")
    body = _record_field(sample, "noticia")
    parsed_raw = _record_field(sample, "data")

    if not url or not _valid_http_url(url):
        raise AssertionError(f"{site_key}: URL inválida ou ausente em descoberta positiva")
    if not title:
        raise AssertionError(f"{site_key}: título ausente em descoberta positiva")
    if not body:
        raise AssertionError(f"{site_key}: corpo ausente em descoberta positiva")
    if body == title:
        raise AssertionError(f"{site_key}: corpo idêntico ao título (snippet/wrapper)")
    combined = f"{title} {body}".strip()
    if len(combined) < min_body_chars:
        raise AssertionError(
            f"{site_key}: corpo curto demais ({len(combined)} < {min_body_chars}) "
            "— snippet/título não conta como extração integral."
        )
    if not parsed_raw:
        raise AssertionError(f"{site_key}: data pública ausente")
    try:
        article_d = date.fromisoformat(parsed_raw[:10])
    except ValueError as exc:
        raise AssertionError(f"{site_key}: data inválida {parsed_raw!r}") from exc
    if article_d < since_d or article_d > until_d:
        raise AssertionError(f"{site_key}: data {parsed_raw} fora de {since_d}–{until_d}")
    if require_entity:
        matches = entity_runtime.match_entities(combined)
        if (
            not matches
            or matches[0].company == PENDING_COMPANY
            or matches[0].company != "Sabesp"
        ):
            raise AssertionError(f"{site_key}: registro sem pertinência Sabesp substantiva")
    if sentinel_url_substring and not _url_matches_sentinel(url, sentinel_url_substring):
        raise AssertionError(
            f"{site_key}: URL não corresponde à sentinela esperada ({sentinel_url_substring})"
        )


def assert_positive_discovery(
    records: list,
    *,
    site_key: str,
    since: str,
    until: str,
    min_records: int = 1,
    min_body_chars: int = 80,
    require_entity: bool = True,
    sentinel_url_substring: str | None = None,
) -> None:
    """Contrato de descoberta positiva — lista vazia ou corpo mínimo é falha explícita."""
    if not isinstance(records, list):
        raise AssertionError(f"{site_key}: scrape não retornou lista")
    if len(records) < 1 and min_records > 0:
        raise AssertionError(
            f"{site_key}: {len(records)} registros (<{min_records}) em {since}–{until} "
            "(descoberta/extração; não confundir com smoke de conectividade)."
        )

    since_d = datetime.strptime(since, "%Y-%m-%d").date()
    until_d = datetime.strptime(until, "%Y-%m-%d").date()
    entity_runtime = resolve_entity_runtime({"sector_id": "Saneamento"})

    validated = 0
    if sentinel_url_substring:
        for sample in records:
            url = _record_field(sample, "url")
            if _url_matches_sentinel(url, sentinel_url_substring):
                try:
                    _validate_positive_record(
                        sample,
                        site_key=site_key,
                        since_d=since_d,
                        until_d=until_d,
                        min_body_chars=min_body_chars,
                        require_entity=require_entity,
                        entity_runtime=entity_runtime,
                        sentinel_url_substring=sentinel_url_substring,
                    )
                except AssertionError:
                    continue
                validated += 1
                break
    else:
        for sample in records:
            try:
                _validate_positive_record(
                    sample,
                    site_key=site_key,
                    since_d=since_d,
                    until_d=until_d,
                    min_body_chars=min_body_chars,
                    require_entity=require_entity,
                    entity_runtime=entity_runtime,
                    sentinel_url_substring=None,
                )
            except AssertionError:
                continue
            validated += 1

    if validated < min_records:
        if len(records) == 1 and not sentinel_url_substring:
            _validate_positive_record(
                records[0],
                site_key=site_key,
                since_d=since_d,
                until_d=until_d,
                min_body_chars=min_body_chars,
                require_entity=require_entity,
                entity_runtime=entity_runtime,
                sentinel_url_substring=None,
            )
        if len(records) == 1 and sentinel_url_substring:
            url = _record_field(records[0], "url")
            if not _url_matches_sentinel(url, sentinel_url_substring):
                raise AssertionError(
                    f"{site_key}: URL não corresponde à sentinela esperada ({sentinel_url_substring})"
                )
            _validate_positive_record(
                records[0],
                site_key=site_key,
                since_d=since_d,
                until_d=until_d,
                min_body_chars=min_body_chars,
                require_entity=require_entity,
                entity_runtime=entity_runtime,
                sentinel_url_substring=sentinel_url_substring,
            )
        raise AssertionError(
            f"{site_key}: {validated} registro(s) válido(s) (<{min_records}) em {since}–{until}"
        )