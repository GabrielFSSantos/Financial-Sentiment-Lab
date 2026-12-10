"""Recuperação de campanha a partir de manifesto de descoberta complementar."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import shutil
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from modules.datasets.benchmark_protection import BenchmarkProtectionError, exclusion_reason
from modules.datasets.protection_load import load_protection_for_development
from modules.scrapers import PROJECT_ROOT
from modules.scrapers.campaign.complementary_discovery import (
    complementary_matrix_summary_payload,
    entry_is_diagnostic_fetch,
    manifest_is_diagnostic_only,
    normalize_url_entries,
    search_hit_from_complementary_entry,
    validate_complementary_manifest,
    validate_complementary_manifest_for_execution,
    validate_complementary_run_id,
    validate_effective_backlog_job_id,
    validate_recovered_complementary_row,
)
from modules.scrapers.campaign.loader import campaign_fingerprint, load_campaign, write_run_manifest
from modules.scrapers.config.loader import load_scrapers_configuration
from modules.scrapers.pipeline.runner import import_scraper
from modules.scrapers.schema.outcomes import ScrapeAttempt, ScrapeOutcome, append_url_attempts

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
def _url_prefetch_block(
    protection,
    *,
    url: str,
) -> str | None:
    if protection is None:
        return None
    return exclusion_reason(protection=protection, record_id="", url=url)


def _record_block(protection, record: dict[str, Any] | None, *, url: str) -> str | None:
    if protection is None:
        return None
    body = str((record or {}).get("noticia") or "").strip()
    text_sha = hashlib.sha256(body.encode("utf-8")).hexdigest() if body else ""
    return exclusion_reason(
        protection=protection,
        record_id=str((record or {}).get("id") or ""),
        url=str((record or {}).get("url") or url),
        text_sha256=text_sha,
    )


def _persist_url_attempts(
    run_root: Path,
    *,
    source: str,
    attempts: list[ScrapeAttempt],
) -> None:
    if not attempts:
        return
    attempts_dir = run_root / "url_attempts"
    attempts_dir.mkdir(parents=True, exist_ok=True)
    log_path = attempts_dir / f"{source}_complementary.jsonl"
    append_url_attempts(log_path, attempts)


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
        "--campaign-revision",
        default="",
        help="Revisão da campanha no manifesto de run (default: manifest.campaign_revision ou b31).",
    )
    parser.add_argument(
        "--skip-urls",
        nargs="*",
        default=(),
        help="URLs já materializadas — não repetir fetch complementar.",
    )
    parser.add_argument(
        "--allow-diagnostic-manifest",
        action="store_true",
        help="Permite manifesto marcado como diagnóstico (sem fetch de elegíveis).",
    )
    parser.add_argument(
        "--allow-backlog-job-override",
        action="store_true",
        help="Permite --backlog-job-id divergente do manifesto (validação do valor final).",
    )
    args = parser.parse_args()

    if args.max_urls < 1:
        print("max_urls_must_be_positive", file=sys.stderr)
        return 2

    manifest_path = args.manifest if args.manifest.is_absolute() else PROJECT_ROOT / args.manifest
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    err = validate_complementary_manifest(manifest)
    if err:
        print(f"manifest_invalid:{err}", file=sys.stderr)
        return 2

    manifest_job = str(manifest.get("backlog_job_id") or "").strip()
    cli_job = str(args.backlog_job_id or "").strip()
    if cli_job and manifest_job and cli_job != manifest_job and not args.allow_backlog_job_override:
        print("backlog_job_override_requires_flag:use --allow-backlog-job-override", file=sys.stderr)
        return 2

    effective_job_for_validation = cli_job or manifest_job
    exec_err = validate_complementary_manifest_for_execution(
        manifest,
        allow_diagnostic=bool(args.allow_diagnostic_manifest),
        backlog_job_id=effective_job_for_validation or None,
    )
    if exec_err:
        print(f"manifest_not_executable:{exec_err}", file=sys.stderr)
        return 2

    if effective_job_for_validation:
        job_err = validate_effective_backlog_job_id(manifest, effective_job_for_validation)
        if job_err:
            print(f"backlog_job_invalid:{job_err}", file=sys.stderr)
            return 2

    run_err = validate_complementary_run_id(args.run_id, manifest=manifest)
    if run_err:
        print(f"run_invalid:{run_err}", file=sys.stderr)
        return 2

    source = str(manifest.get("source") or "").strip()
    site_key = _SITE_ALIASES.get(source, source)
    since_s = str(manifest.get("since") or "")[:10]
    until_s = str(manifest.get("until") or "")[:10]
    since_d = date.fromisoformat(since_s)
    until_d = date.fromisoformat(until_s)

    run_root = PROJECT_ROOT / f"data/campaigns/sabesp_expansao_2026/scrapers/runs/{args.run_id}"
    if run_root.exists() and any(run_root.iterdir()):
        print("run_id_exists:use explicit resume contract to overwrite", file=sys.stderr)
        return 2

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
    scraper.defaults.pop("url_attempts_log", None)

    raw_dir = run_root / "raw"
    staging_dir = run_root / "_staging_complementary"
    staging_dir.mkdir(parents=True, exist_ok=True)
    raw_dir.mkdir(parents=True, exist_ok=True)
    ledger = run_root / "complementary_recovery_attempts.jsonl"
    cfg_hash = campaign_fingerprint(campaign=campaign, scrapers_config=PROJECT_ROOT / args.config)

    backlog_job_id = (
        str(args.backlog_job_id or "").strip()
        or str(manifest.get("backlog_job_id") or "").strip()
        or None
    )

    campaign_revision = (
        str(args.campaign_revision or "").strip()
        or str(manifest.get("campaign_revision") or "").strip()
        or "b31_20261209"
    )

    def _finalize_staging_to_raw() -> None:
        out_csv = raw_dir / f"{site_key}.csv"
        with out_csv.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=_CSV_FIELDS)
            writer.writeheader()
            writer.writerows(eligible)
        if staging_dir.is_dir():
            shutil.rmtree(staging_dir, ignore_errors=True)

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
        campaign_revision=campaign_revision,
        backlog_job_id=backlog_job_id,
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

    skip_norm = {
        str(u or "").strip().split("#", 1)[0]
        for u in (args.skip_urls or ())
        if str(u or "").strip()
    }
    diagnostic_only_run = manifest_is_diagnostic_only(manifest)
    entries = []
    for entry in normalize_url_entries(manifest):
        url = str(entry.get("url") or "").strip()
        if not url:
            continue
        if url.split("#", 1)[0] in skip_norm:
            continue
        entries.append(entry)
        if len(entries) >= args.max_urls:
            break
    eligible: list[dict[str, str]] = []
    attempts: list[dict[str, Any]] = []
    scrape_attempts: list[ScrapeAttempt] = []

    for entry in entries:
        url = str(entry.get("url") or "").strip()
        if not url:
            continue
        prefetch = _url_prefetch_block(protection, url=url)
        if prefetch:
            attempt = {
                "url": url,
                "index_url": entry.get("index_url"),
                "query": entry.get("query") or manifest.get("query"),
                "provider": manifest.get("provider"),
                "status": "blocked_protection",
                "reject_reason": prefetch,
                "phase": "prefetch",
                "body_len": 0,
            }
            attempts.append(attempt)
            scrape_attempts.append(
                ScrapeAttempt(
                    url=url,
                    site_key=site_key,
                    outcome=ScrapeOutcome.QUALITY_REJECTED,
                    query=str(entry.get("query") or manifest.get("query") or "") or None,
                    detail=f"blocked_protection:{prefetch}",
                    extra={"phase": "prefetch", "discovery_mode": "complementary_discovery"},
                )
            )
            continue

        url_attempts: list[ScrapeAttempt] = []
        seen: set[str] = set()
        record, miss = scraper._fetch_article(
            search_hit_from_complementary_entry(entry),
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
        scrape_attempts.extend(url_attempts)

        prot_block = _record_block(protection, record, url=url)
        if prot_block:
            attempt = {
                "url": url,
                "index_url": entry.get("index_url"),
                "query": entry.get("query") or manifest.get("query"),
                "provider": manifest.get("provider"),
                "status": "blocked_protection",
                "reject_reason": prot_block,
                "phase": "post_fetch",
                "body_len": len(str((record or {}).get("noticia") or "")),
                "observed_title": (record or {}).get("titulo") or "",
                "observed_data": (record or {}).get("data") or "",
            }
            attempts.append(attempt)
            scrape_attempts.append(
                ScrapeAttempt(
                    url=url,
                    site_key=site_key,
                    outcome=ScrapeOutcome.QUALITY_REJECTED,
                    query=str(entry.get("query") or manifest.get("query") or "") or None,
                    detail=f"blocked_protection:{prot_block}",
                    extra={"phase": "post_fetch", "discovery_mode": "complementary_discovery"},
                )
            )
            if staging_dir.is_dir():
                shutil.rmtree(staging_dir, ignore_errors=True)
            staging_dir.mkdir(parents=True, exist_ok=True)
            continue

        body = (record or {}).get("noticia") or ""
        is_diagnostic = diagnostic_only_run or entry_is_diagnostic_fetch(entry, manifest)
        date_meta_ok: dict[str, Any] = {}
        if record and miss == "ok" and not is_diagnostic:
            date_err, date_meta_ok = validate_recovered_complementary_row(
                entry=entry,
                record=record,
                manifest=manifest,
                since_d=since_d,
                until_d=until_d,
                backlog_job_id=backlog_job_id,
            )
            if date_err:
                attempt = {
                    "url": url,
                    "index_url": entry.get("index_url"),
                    "query": entry.get("query") or manifest.get("query"),
                    "provider": manifest.get("provider"),
                    "status": "rejected",
                    "reject_reason": date_err,
                    "phase": "post_fetch_date_validation",
                    "body_len": len(body),
                    "observed_title": (record or {}).get("titulo") or "",
                    "observed_data": (record or {}).get("data") or "",
                    **date_meta_ok,
                }
                attempts.append(attempt)
                continue

        if is_diagnostic:
            diag_ok = bool(record) and miss == "ok"
            attempt = {
                "url": url,
                "index_url": entry.get("index_url"),
                "query": entry.get("query") or manifest.get("query"),
                "provider": manifest.get("provider"),
                "status": "diagnostic" if diag_ok else "diagnostic_rejected",
                "recovery_mode": "diagnostic_fetch",
                "reject_reason": None if diag_ok else miss,
                "phase": "post_fetch",
                "body_len": len(body),
                "observed_title": (record or {}).get("titulo") or "",
                "observed_data": (record or {}).get("data") or "",
            }
            attempts.append(attempt)
            continue

        status = "eligible" if record and miss == "ok" else "rejected"
        attempt = {
            "url": url,
            "index_url": entry.get("index_url"),
            "query": entry.get("query") or manifest.get("query"),
            "provider": manifest.get("provider"),
            "status": status,
            "reject_reason": None if status == "eligible" else miss,
            "phase": "post_fetch",
            "body_len": len(body),
            "observed_title": (record or {}).get("titulo") or "",
            "observed_data": (record or {}).get("data") or "",
            **date_meta_ok,
        }
        attempts.append(attempt)
        if status != "eligible":
            continue
        if entry_is_diagnostic_fetch(entry, manifest):
            continue
        row = {k: str(record.get(k) or "") for k in _CSV_FIELDS}
        if str(manifest.get("correction_policy") or "").strip():
            manifest_date = str(date_meta_ok.get("manifest_date_iso") or "").strip()[:10]
            if manifest_date and row.get("data", "")[:10] != manifest_date:
                row["data"] = manifest_date
                attempt["canonical_date_applied"] = manifest_date
        staging_path = staging_dir / f"{len(eligible):04d}_{hashlib.sha256(url.encode()).hexdigest()[:12]}.json"
        staging_path.write_text(json.dumps(row, ensure_ascii=False), encoding="utf-8")
        eligible.append(row)

    _persist_url_attempts(run_root, source=site_key, attempts=scrape_attempts)
    _finalize_staging_to_raw()
    with ledger.open("w", encoding="utf-8") as handle:
        for row in attempts:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")

    STAMP_BR = datetime.now(ZoneInfo("America/Sao_Paulo")).isoformat()
    blocked = sum(1 for a in attempts if a.get("status") == "blocked_protection")
    diagnostic_count = sum(
        1 for a in attempts if str(a.get("status") or "").startswith("diagnostic")
    )
    summary = {
        "run_id": args.run_id,
        "source": source,
        "discovery_mode": "complementary_discovery",
        "manifest": manifest_path.relative_to(PROJECT_ROOT).as_posix(),
        "urls_supplied": len(entries),
        "urls_attempted": len(attempts),
        "urls_blocked_protection": blocked,
        "urls_recovered_eligible": len(eligible),
        "urls_diagnostic": diagnostic_count,
        "urls_rejected": sum(1 for a in attempts if a.get("status") == "rejected"),
        "generated_at": STAMP_BR,
        "attempts": attempts,
        "coverage_note": "complementary_recovery_does_not_imply_historical_route_completeness",
        "diagnostic_only_manifest": manifest_is_diagnostic_only(manifest),
    }
    meta_dir = PROJECT_ROOT / f"outputs/campaigns/sabesp_expansao_2026/scrape/{args.run_id}"
    meta_dir.mkdir(parents=True, exist_ok=True)
    (meta_dir / "complementary_recovery_summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    comp_metrics = {
        "urls_supplied": len(entries),
        "urls_eligible": len(eligible),
        "urls_blocked": blocked,
    }
    matrix_summary = complementary_matrix_summary_payload(
        site_key=site_key,
        eligible_rows=eligible,
        index_window_since=since_s,
        index_window_until=until_s,
        complementary_metrics=comp_metrics,
    )
    if not eligible:
        matrix_summary["operational"]["state"] = "no_eligible"
    (meta_dir / "matrix_summary.json").write_text(
        json.dumps(matrix_summary, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({"eligible": len(eligible), "summary": str(meta_dir / "complementary_recovery_summary.json")}))
    if manifest_is_diagnostic_only(manifest) or diagnostic_count:
        return 0 if attempts else 1
    return 0 if eligible else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except BenchmarkProtectionError as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(2) from exc