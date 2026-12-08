"""Helpers compartilhados para testes live de scrapers (campanha Sabesp)."""

from __future__ import annotations

import re
import uuid
from datetime import date, datetime
from pathlib import Path

import yaml

from modules.scrapers.campaign.loader import apply_campaign_to_overlay, load_campaign
from modules.scrapers.config.loader import ScrapersConfiguration, SiteConfiguration, load_scrapers_configuration
from modules.scrapers.pipeline.runner import import_scraper
from modules.scrapers.schema.entities import PENDING_COMPANY, resolve_entity_runtime

EXPANSION_CONFIG = "configs/scrapers_expansion.yaml"
CAMPAIGN_CONFIG = "configs/campaigns/sabesp_expansao_2026/campaign.yaml"


def campaign_scrapers_configuration(
    project_root: Path, *, site_key: str | None = None
) -> ScrapersConfiguration:
    campaign = load_campaign(project_root / CAMPAIGN_CONFIG)
    overlay = yaml.safe_load((project_root / EXPANSION_CONFIG).read_text(encoding="utf-8"))
    overlay = apply_campaign_to_overlay(overlay, campaign)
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
    if len(records) < min_records:
        raise AssertionError(
            f"{site_key}: {len(records)} registros (<{min_records}) em {since}–{until} "
            "(descoberta/extração; não confundir com smoke de conectividade)."
        )

    since_d = datetime.strptime(since, "%Y-%m-%d").date()
    until_d = datetime.strptime(until, "%Y-%m-%d").date()
    entity_runtime = resolve_entity_runtime({"sector_id": "Saneamento"})

    validated = 0
    for idx, sample in enumerate(records):
        url = _record_field(sample, "url")
        title = _record_field(sample, "titulo")
        body = _record_field(sample, "noticia")
        parsed_raw = _record_field(sample, "data")
        if not url:
            if idx == 0:
                raise AssertionError(f"{site_key}: registro sem URL em descoberta positiva")
            continue
        if not body and idx == 0:
            raise AssertionError(f"{site_key}: primeiro registro sem corpo")
        if title and body == title and idx == 0:
            raise AssertionError(f"{site_key}: corpo idêntico ao título (snippet/wrapper)")
        combined = f"{title} {body}".strip()
        if len(combined) < min_body_chars and idx == 0:
            raise AssertionError(
                f"{site_key}: corpo curto demais ({len(combined)} < {min_body_chars}) "
                "— snippet/título não conta como extração integral."
            )
        if parsed_raw:
            try:
                article_d = date.fromisoformat(parsed_raw[:10])
            except ValueError as exc:
                if idx == 0:
                    raise AssertionError(f"{site_key}: data inválida {parsed_raw!r}") from exc
                continue
            if article_d < since_d or article_d > until_d:
                if idx == 0:
                    raise AssertionError(
                        f"{site_key}: data {parsed_raw} fora de {since}–{until}"
                    )
                continue
        if require_entity and combined:
            matches = entity_runtime.match_entities(combined)
            if not matches or matches[0].company == PENDING_COMPANY:
                if idx == 0:
                    raise AssertionError(f"{site_key}: primeiro registro sem pertinência Sabesp")
                continue
        if sentinel_url_substring and sentinel_url_substring.lower() not in url.lower():
            if idx == 0:
                raise AssertionError(
                    f"{site_key}: URL não corresponde à sentinela esperada ({sentinel_url_substring})"
                )
            continue
        validated += 1

    if validated < 1:
        raise AssertionError(
            f"{site_key}: nenhum registro passou contrato integral em {since}–{until}"
        )