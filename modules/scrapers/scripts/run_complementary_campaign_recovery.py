"""Recuperação de campanha a partir de manifesto de descoberta complementar."""

from __future__ import annotations

import argparse
import csv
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
from modules.scrapers.campaign.complementary_discovery import (
    normalize_url_entries,
    validate_complementary_manifest,
)
from modules.scrapers.campaign.loader import campaign_fingerprint, load_campaign, write_run_manifest
from modules.scrapers.config.loader import load_scrapers_configuration
from modules.scrapers.core.search import SearchHit
from modules.scrapers.pipeline.runner import import_scraper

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
_SITE_ALIASES = {
    "agencia_brasil": "agencia_brasil",
    "cetesb": "cetesb",
    "mp_sp": "mp_sp",
}


def _hit(url: str) -> SearchHit:
    return SearchHit(url=url, title="", published="")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--backlog-job-id", default="")
    parser.add_argument("--config", default="configs/scrapers_expansion.yaml", type=Path)
    parser.add_argument(
        "--protection-manifest",
        default="configs/campaigns/sabesp_expansao_2026/benchmark/scientific_protection_manifest.json",
        type=Path,
    )
    parser.add_argument("--max-urls", type=int, default=12)
    parser.add_argument(
        "--institutional",
        action="store_true",
        help="Fontes reguladoras (cetesb/mp_sp): sem verificação freshness do manifesto jornalístico.",
    )
    args = parser.parse_args()

    manifest_path = args.manifest if args.manifest.is_absolute() else PROJECT_ROOT / args.manifest
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    err = validate_complementary_manifest(manifest)
    if err:
        print(f"manifest_invalid:{err}", file=sys.stderr)
        return 2

    source = str(manifest.get("source") or "").strip()
    site_key = _SITE_ALIASES.get(source, source)
    since_s = str(manifest.get("since") or "")[:10]
    until_s = str(manifest.get("until") or "")[:10]
    since_d = date.fromisoformat(since_s)
    until_d = date.fromisoformat(until_s)

    protection = None
    if source not in {"cetesb", "mp_sp"} and not args.institutional:
        protection = load_protection_for_development(
            PROJECT_ROOT / args.protection_manifest,
            require_freshness=True,
        )
    campaign = load_campaign(PROJECT_ROOT / "configs/campaigns/sabesp_expansao_2026/campaign.yaml")
    configuration = load_scrapers_configuration(
        project_root=PROJECT_ROOT,
        config_path=PROJECT_ROOT / args.config,
    )
    matches = configuration.enabled_sites(site_key=site_key)
    if not matches:
        print(f"site_disabled:{site_key}", file=sys.stderr)
        return 2
    site = matches[0]
    scraper = import_scraper(site.adapter)(configuration, site)
    scraper.defaults["campaign_run_id"] = args.run_id

    run_root = PROJECT_ROOT / f"data/campaigns/sabesp_expansao_2026/scrapers/runs/{args.run_id}"
    raw_dir = run_root / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    ledger = run_root / "complementary_recovery_attempts.jsonl"
    cfg_hash = campaign_fingerprint(campaign=campaign, scrapers_config=PROJECT_ROOT / args.config)

    write_run_manifest(
        run_root,
        campaign=campaign,
        config_sha256=cfg_hash,
        run_id=args.run_id,
        planned_sites=(site_key,),
        since=since_s,
        until=until_s,
        matrix_sites=(site_key,),
        matrix_since=since_s,
        matrix_until=until_s,
        matrix_cells_planned=1,
        collection_round=str(manifest.get("collection_round") or "full_recollection_b11"),
        campaign_revision="b28_20261209",
        backlog_job_id=str(args.backlog_job_id or "").strip() or None,
        run_purpose="complementary_discovery",
    )
    run_manifest_path = run_root / "run_manifest.json"
    existing = json.loads(run_manifest_path.read_text(encoding="utf-8"))
    existing["discovery_mode"] = "complementary_discovery"
    existing["complementary_manifest"] = manifest_path.relative_to(PROJECT_ROOT).as_posix()
    existing["source"] = source
    run_manifest_path.write_text(json.dumps(existing, indent=2), encoding="utf-8")
    (run_root / "complementary_discovery_manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    entries = normalize_url_entries(manifest)[: args.max_urls]
    eligible: list[dict[str, str]] = []
    attempts: list[dict[str, Any]] = []

    for entry in entries:
        url = str(entry.get("url") or "").strip()
        if not url:
            continue
        url_attempts: list[Any] = []
        seen: set[str] = set()
        record, miss = scraper._fetch_article(
            _hit(url),
            since_date=since_d,
            until_date=until_d,
            timeout=45.0,
            delay=1.0,
            min_chars=40,
            seen_urls=seen,
            state=None,
            collection_mode="strict",
            url_attempts=url_attempts,
            search_query_label="complementary_discovery",
        )
        body = (record or {}).get("noticia") or ""
        prot_block = None
        if protection is not None:
            prot_block = exclusion_reason(
                protection=protection,
                record_id=str((record or {}).get("id") or ""),
                url=url,
            )
        status = "blocked_protection" if prot_block else ("eligible" if record and miss == "ok" else "rejected")
        attempt = {
            "url": url,
            "index_url": entry.get("index_url"),
            "query": entry.get("query") or manifest.get("query"),
            "provider": manifest.get("provider"),
            "status": status,
            "reject_reason": prot_block or miss,
            "body_len": len(body),
            "observed_title": (record or {}).get("titulo") or "",
            "observed_data": (record or {}).get("data") or "",
        }
        attempts.append(attempt)
        if status != "eligible":
            continue
        eligible.append({k: str(record.get(k) or "") for k in _CSV_FIELDS})

    out_csv = raw_dir / f"{site_key}.csv"
    with out_csv.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=_CSV_FIELDS)
        writer.writeheader()
        writer.writerows(eligible)
    with ledger.open("w", encoding="utf-8") as handle:
        for row in attempts:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")

    summary = {
        "run_id": args.run_id,
        "source": source,
        "discovery_mode": "complementary_discovery",
        "manifest": manifest_path.relative_to(PROJECT_ROOT).as_posix(),
        "urls_attempted": len(entries),
        "eligible": len(eligible),
        "rejected": sum(1 for a in attempts if a.get("status") == "rejected"),
        "blocked_protection": sum(1 for a in attempts if a.get("status") == "blocked_protection"),
        "generated_at": datetime.now(ZoneInfo("America/Sao_Paulo")).isoformat(),
        "attempts": attempts,
    }
    meta_dir = PROJECT_ROOT / f"outputs/campaigns/sabesp_expansao_2026/scrape/{args.run_id}"
    meta_dir.mkdir(parents=True, exist_ok=True)
    (meta_dir / "complementary_recovery_summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    matrix_summary = {
        "cells_planned": 1,
        "entries": [
            {
                "site": site_key,
                "since": since_s,
                "until": until_s,
                "coverage_status": "discovery_incomplete" if len(eligible) < len(entries) else "complete_for_defined_routes",
                "status": "ok",
                "added_rows": len(eligible),
            }
        ],
        "operational": {
            "cells_planned_scope": 1,
            "cells_complete_routes": 1 if eligible else 0,
            "state": "discovery_incomplete",
        },
    }
    (meta_dir / "matrix_summary.json").write_text(
        json.dumps(matrix_summary, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({"eligible": len(eligible), "summary": str(meta_dir / "complementary_recovery_summary.json")}))
    return 0 if eligible else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except BenchmarkProtectionError as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(2) from exc