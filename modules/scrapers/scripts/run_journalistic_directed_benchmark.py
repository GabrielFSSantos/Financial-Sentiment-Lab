"""Recuperação dirigida de URLs jornalísticas — contrato de avaliação."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import yaml

from modules.datasets.benchmark_protection import BenchmarkProtectionError, exclusion_reason
from modules.datasets.protection_load import load_protection_for_development
from modules.scrapers import PROJECT_ROOT
from modules.scrapers.benchmark.portal_hosts import portal_key_for_url
from modules.scrapers.config.loader import load_scrapers_configuration
from modules.scrapers.core.search import SearchHit
from modules.scrapers.pipeline.runner import import_scraper
from modules.scrapers.scripts.materialize_journalistic_benchmark_urls import _load_rows

_PORTAL_TO_SITE = {
    "g1": "g1_economia",
    "infomoney": "infomoney",
    "money_times": "money_times",
    "valor": "valor",
    "exame": "exame",
}
_CSV_FIELDS = [
    "id",
    "data",
    "empresa",
    "setor",
    "ticker",
    "titulo",
    "noticia",
    "fonte",
    "url",
]


def _hit(url: str) -> SearchHit:
    return SearchHit(url=url, title="", published="")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url-manifest", required=True, type=Path)
    parser.add_argument("--run-id", required=True)
    parser.add_argument(
        "--config",
        default="configs/scrapers_expansion.yaml",
        type=Path,
    )
    parser.add_argument(
        "--protection-manifest",
        default="configs/campaigns/sabesp_expansao_2026/benchmark/scientific_protection_manifest.json",
        type=Path,
    )
    parser.add_argument("--since", default="2022-05-02")
    parser.add_argument("--until", default="2026-12-06")
    parser.add_argument("--max-per-portal", type=int, default=15)
    parser.add_argument("--portals", nargs="*", default=list(_PORTAL_TO_SITE))
    parser.add_argument(
        "--skip-freshness",
        action="store_true",
        help="Desliga verificação de freshness (apenas diagnóstico local).",
    )
    args = parser.parse_args()

    manifest_path = PROJECT_ROOT / args.protection_manifest
    protection = load_protection_for_development(
        manifest_path,
        require_freshness=not args.skip_freshness,
    )
    manifest = yaml.safe_load((PROJECT_ROOT / args.url_manifest).read_text(encoding="utf-8"))
    configuration = load_scrapers_configuration(
        project_root=PROJECT_ROOT,
        config_path=PROJECT_ROOT / args.config,
    )
    strict_rows = {
        r.get("url"): r
        for r in _load_rows(PROJECT_ROOT / "data/water_utilities_corpus/articles_strict_sabesp.csv")
    }
    since_d = date.fromisoformat(args.since[:10])
    until_d = date.fromisoformat(args.until[:10])

    run_root = PROJECT_ROOT / f"data/campaigns/sabesp_expansao_2026/scrapers/runs/{args.run_id}"
    raw_dir = run_root / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    ledger_path = run_root / "directed_attempts.jsonl"

    summary: dict[str, Any] = {"portals": {}, "run_id": args.run_id}

    for portal in args.portals:
        block = (manifest.get("portals") or {}).get(portal) or {}
        urls = [u["url"] if isinstance(u, dict) else u for u in block.get("urls", [])]
        urls = urls[: args.max_per_portal]
        site_key = _PORTAL_TO_SITE.get(portal, portal)
        matches = configuration.enabled_sites(site_key=site_key)
        if not matches:
            summary["portals"][portal] = {"error": "site_disabled"}
            continue
        site = matches[0]
        scraper = import_scraper(site.adapter)(configuration, site)
        eligible: list[dict[str, str]] = []
        attempts: list[dict[str, Any]] = []
        for url in urls:
            hist = strict_rows.get(url) or {}
            hist_id = str(hist.get("id") or "")
            if hist_id and exclusion_reason(protection=protection, record_id=hist_id, url=url):
                attempts.append(
                    {"url": url, "status": "blocked_protection", "record_id": hist_id}
                )
                continue
            url_attempts: list[dict[str, Any]] = []
            seen: set[str] = set()
            record, miss = scraper._fetch_article(
                _hit(url),
                since_date=since_d,
                until_date=until_d,
                timeout=30.0,
                delay=0.0,
                min_chars=40,
                seen_urls=seen,
                state=None,
                collection_mode="strict",
                url_attempts=url_attempts,
                search_query_label="benchmark_directed",
            )
            body = (record or {}).get("noticia") or ""
            accepted = bool(record and body.strip() and miss == "ok")
            status = "eligible" if accepted else "rejected"
            attempt = {
                "url": url,
                "final_url": url,
                "status": status,
                "reject_reason": miss,
                "observed_title": (record or {}).get("titulo") or "",
                "observed_data": (record or {}).get("data") or "",
                "body_len": len(body),
                "reference_id": hist_id or None,
                "reference_title": hist.get("titulo") if hist else None,
                "reference_data": hist.get("data") if hist else None,
                "url_attempts": [
                    u.to_json() if hasattr(u, "to_json") else u for u in url_attempts
                ],
            }
            attempts.append(attempt)
            if status != "eligible":
                continue
            rid = hist_id or f"{site_key}_{hashlib.sha256(url.encode()).hexdigest()[:12]}"
            eligible.append(
                {
                    "id": rid,
                    "data": attempt["observed_data"],
                    "empresa": "Sabesp",
                    "setor": "Saneamento",
                    "ticker": "SBSP3",
                    "titulo": attempt["observed_title"],
                    "noticia": body,
                    "fonte": site_key,
                    "url": url,
                }
            )
        out_csv = raw_dir / f"{site_key}.csv"
        with out_csv.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=_CSV_FIELDS)
            writer.writeheader()
            writer.writerows(eligible)
        with ledger_path.open("a", encoding="utf-8") as handle:
            for att in attempts:
                handle.write(json.dumps({"portal": portal, **att}, ensure_ascii=False) + "\n")
        summary["portals"][portal] = {
            "urls_attempted": len(urls),
            "body_nonempty": sum(1 for a in attempts if a.get("body_len", 0) > 0),
            "eligible_count": sum(1 for a in attempts if a.get("status") == "eligible"),
            "eligible_written": len(eligible),
            "rejected": sum(1 for a in attempts if a.get("status") == "rejected"),
            "blocked_protection": sum(1 for a in attempts if a.get("status") == "blocked_protection"),
            "csv": out_csv.relative_to(PROJECT_ROOT).as_posix(),
        }

    meta_path = (
        PROJECT_ROOT
        / f"outputs/campaigns/sabesp_expansao_2026/scrape/meta/runs/{args.run_id}/journalistic_directed_summary.json"
    )
    meta_path.parent.mkdir(parents=True, exist_ok=True)
    summary["generated_at"] = datetime.now(ZoneInfo("America/Sao_Paulo")).isoformat()
    summary["evaluation_contract"] = "eligible_csv_only_ok_rows_not_historical_fallback"
    meta_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print(meta_path)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except BenchmarkProtectionError as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(2) from exc