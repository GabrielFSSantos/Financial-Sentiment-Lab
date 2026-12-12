"""Matriz fonte × mês para recoleta histórica (DR-034)."""

from __future__ import annotations

import argparse
import json
from datetime import date, datetime, timezone
from pathlib import Path

import yaml

from modules.scrapers import PROJECT_ROOT
from modules.scrapers.campaign.loader import (
    apply_campaign_to_overlay,
    campaign_fingerprint,
    git_execution_identity,
    load_campaign,
    resume_preflight_exit_code,
    write_run_manifest,
)
from modules.scrapers.campaign.coverage_consolidation import summarize_operational_with_state
from modules.scrapers.cli.matrix_run import (
    RunLockHandle,
    acquire_run_lock,
    atomic_write_json,
    load_completed_cells,
    merge_matrix_summaries,
    record_lock_blocked_attempt,
    release_run_lock,
    summarize_operational,
)
from modules.scrapers.config.loader import load_scrapers_configuration
from modules.scrapers.pipeline.runner import run_scrape
from modules.scrapers.runtime.playwright_preflight import PlaywrightRuntimeError, run_playwright_smoke
from modules.scrapers.campaign.coverage_status import matrix_coverage_status
from modules.scrapers.schema.outcomes import ScrapeRunMeta, append_attempt_log


def _site_uses_playwright(configuration, site_key: str) -> bool:
    for site in configuration.sites:
        if site.key == site_key:
            strat = str(site.scraping.get("search_strategy", "")).lower()
            if strat in {"playwright", "playwright_listing"}:
                return True
            if strat == "route_listing" and bool(site.scraping.get("route_listing_playwright")):
                return True
            if bool(site.scraping.get("playwright_fetch")):
                return True
    return False


from modules.scrapers.campaign.time_windows import month_windows as _month_windows


def _load_existing_summary(summary_path: Path) -> dict | None:
    if not summary_path.is_file():
        return None
    try:
        return json.loads(summary_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None


def _planned_cells(
    sites: list[str],
    windows: list[tuple[str, str]],
    completed: set[tuple[str, str, str]],
    log: list[dict],
) -> tuple[int, int]:
    planned = len(sites) * len(windows)
    ok_like = {"ok", "skipped_resume", "dry_run"}
    finished = sum(1 for e in log if e.get("status") in ok_like)
    return planned, finished


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Recoleta matriz mensal (sem state legado).")
    p.add_argument("--config", default="configs/campaigns/sabesp_scraper_validation/campaign.yaml")
    p.add_argument("--run-id", required=True)
    p.add_argument("--site", help="Rodar só um portal")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--since", help="Sobrescreve início da janela (YYYY-MM-DD)")
    p.add_argument("--until", help="Sobrescreve fim da janela (YYYY-MM-DD)")
    p.add_argument(
        "--exit-mode",
        choices=("strict", "lenient"),
        default="strict",
        help=(
            "strict: falha com células obrigatórias incompletas, discovery incompleto ou erro; "
            "lenient: falha apenas em exceções de célula nesta execução"
        ),
    )
    p.add_argument("--collection-round", default=None)
    p.add_argument("--campaign-revision", default=None)
    p.add_argument("--backlog-job-id", default=None)
    p.add_argument("--collection-attempt-id", default=None)
    p.add_argument("--run-purpose", default=None)
    args = p.parse_args(argv)
    cfg_path = PROJECT_ROOT / args.config
    campaign = load_campaign(cfg_path)
    defaults = campaign.run_defaults
    since = str(args.since or defaults.get("since", "2022-05-02"))
    until = str(args.until or defaults.get("until", "2024-04-30"))
    sites = list(campaign.sites)
    if args.site:
        sites = [args.site]
    start = date.fromisoformat(since)
    end = date.fromisoformat(until)
    windows = _month_windows(start, end)
    matrix_since = str(defaults.get("since", since))
    matrix_until = str(defaults.get("planned_end") or defaults.get("until", until))
    matrix_end_date = date.fromisoformat(matrix_until[:10])
    today = date.today()
    if matrix_end_date > today:
        matrix_until = today.isoformat()
        matrix_end_date = today
    matrix_windows = _month_windows(
        date.fromisoformat(matrix_since[:10]),
        matrix_end_date,
    )
    matrix_sites = list(campaign.sites)
    matrix_cells_planned = len(matrix_sites) * len(matrix_windows)
    reports_rel = campaign.paths.get(
        "scrape_reports", "outputs/campaigns/sabesp_scraper_validation/scrape"
    )
    runs_rel = campaign.paths.get(
        "runs_root", "data/campaigns/sabesp_scraper_validation/scrapers/runs"
    )
    reports_dir = PROJECT_ROOT / reports_rel / args.run_id
    scrapers_yaml = PROJECT_ROOT / str(defaults.get("scrapers_config", "configs/scrapers.yaml"))
    run_root = PROJECT_ROOT / runs_rel / args.run_id
    attempts_path = run_root / "attempts.jsonl"
    summary_path = reports_dir / "matrix_summary.json"
    config_sha = campaign_fingerprint(campaign=campaign, scrapers_config=scrapers_yaml)

    if args.dry_run:
        completed_preview = load_completed_cells(
            attempts_path,
            reports_dir=reports_dir,
            require_cell_reports=False,
        )
        print(
            f"DRY-RUN run={args.run_id} células={len(sites)*len(windows)} "
            f"já_ok={len(completed_preview)}"
        )
        return 0

    reports_dir.mkdir(parents=True, exist_ok=True)
    preflight = resume_preflight_exit_code(
        run_root,
        campaign_id=campaign.campaign_id,
        config_sha256=config_sha,
        collection_round=args.collection_round,
        campaign_revision=args.campaign_revision,
    )
    if preflight is not None:
        if preflight == 4:
            print("run_manifest config_sha256 não confere com a configuração atual", flush=True)
        elif preflight == 5:
            print(
                "run_manifest inválido ou ausente com artefatos de run existentes",
                flush=True,
            )
        else:
            print("run_manifest incompatível com retomada", flush=True)
        return preflight
    expansion_mode = campaign.campaign_id == "sabesp_expansao_2026"
    completed = load_completed_cells(
        attempts_path,
        reports_dir=reports_dir,
        expansion_mode=expansion_mode,
    )
    existing_summary = _load_existing_summary(summary_path)
    try:
        lock = acquire_run_lock(
            run_root,
            args.run_id,
            campaign_id=campaign.campaign_id,
            config_sha256=config_sha,
        )
    except SystemExit as exc:
        detail = str(exc)
        record_lock_blocked_attempt(run_root, run_id=args.run_id, detail=detail)
        print(detail, flush=True)
        return 1

    log: list[dict] = []
    exit_code = 0
    try:
        overlay = yaml.safe_load(scrapers_yaml.read_text(encoding="utf-8"))
        overlay = apply_campaign_to_overlay(overlay, campaign)
        overlay.setdefault("defaults", {})
        try:
            rel = run_root.relative_to(PROJECT_ROOT).as_posix()
        except ValueError:
            rel = f"data/runs/{args.run_id}"
        overlay["defaults"]["raw_dir"] = f"{rel}/raw"
        overlay["defaults"]["state_path"] = f"{rel}/.scrape_state.json"
        overlay["defaults"]["collection_mode"] = defaults.get("collection_mode", "strict")
        overlay["defaults"]["campaign_run_id"] = args.run_id
        overlay_path = run_root / "scrapers_overlay.yaml"
        overlay_path.write_text(yaml.dump(overlay, allow_unicode=True), encoding="utf-8")
        configuration = load_scrapers_configuration(
            project_root=PROJECT_ROOT, config_path=overlay_path
        )
        playwright_sites = [s for s in sites if _site_uses_playwright(configuration, s)]
        playwright_blocked = False
        if playwright_sites:
            try:
                run_playwright_smoke()
            except PlaywrightRuntimeError as exc:
                playwright_blocked = True
                print(f"PLAYWRIGHT BLOQUEADO: {exc}", flush=True)
        exec_id = git_execution_identity()
        campaign_raw = yaml.safe_load(campaign.source_path.read_text(encoding="utf-8")) or {}
        adapter_versions = {
            site.key: {
                "adapter": site.adapter,
                "adapter_version": site.scraping.get("adapter_version"),
                "search_strategy": site.scraping.get("search_strategy"),
            }
            for site in configuration.sites
            if site.key in sites
        }
        write_run_manifest(
            run_root,
            campaign=campaign,
            config_sha256=config_sha,
            run_id=args.run_id,
            planned_sites=tuple(sites),
            since=since,
            until=until,
            matrix_sites=tuple(matrix_sites),
            matrix_since=matrix_since,
            matrix_until=matrix_until,
            matrix_cells_planned=matrix_cells_planned,
            collection_round=args.collection_round,
            campaign_revision=args.campaign_revision,
            backlog_job_id=args.backlog_job_id,
            collection_attempt_id=args.collection_attempt_id,
            run_purpose=args.run_purpose,
            git_commit=str(exec_id.get("git_commit") or "unknown"),
            git_dirty=bool(exec_id.get("git_dirty")),
            adapter_versions=adapter_versions,
            acceptance_rules_version=(
                str(campaign_raw.get("acceptance_rules_version"))
                if campaign_raw.get("acceptance_rules_version")
                else None
            ),
        )
        for site_key in sites:
            for w_since, w_until in windows:
                cell_key = (site_key, w_since, w_until)
                entry = {"site": site_key, "since": w_since, "until": w_until, "status": "pending"}
                if cell_key in completed:
                    resumed = None
                    if existing_summary:
                        for prev in existing_summary.get("entries") or []:
                            if (
                                prev.get("site") == site_key
                                and prev.get("since") == w_since
                                and prev.get("until") == w_until
                            ):
                                resumed = dict(prev)
                                break
                    if resumed is not None:
                        resumed["status"] = "skipped_resume"
                        log.append(resumed)
                    else:
                        entry["status"] = "skipped_resume"
                        log.append(entry)
                    continue
                if not configuration.enabled_sites(site_key=site_key):
                    entry["status"] = "skipped_disabled"
                    entry["coverage_status"] = "not_executed"
                    entry["error"] = "site_disabled_in_scrapers_config"
                    log.append(entry)
                    append_attempt_log(attempts_path, entry)
                    continue
                if playwright_blocked and site_key in playwright_sites:
                    entry["status"] = "skipped_playwright"
                    entry["error"] = "playwright_preflight_failed"
                    entry["coverage_status"] = matrix_coverage_status(
                        run_meta=None,
                        cell_error=entry["error"],
                        playwright_skipped=True,
                    )
                    log.append(entry)
                    append_attempt_log(attempts_path, entry)
                    continue
                try:
                    cell_attempts = (
                        run_root
                        / "url_attempts"
                        / f"{site_key}_{w_since}_{w_until}.jsonl"
                    )
                    cell_attempts.parent.mkdir(parents=True, exist_ok=True)
                    cell_config = configuration.__class__(
                        project_root=configuration.project_root,
                        defaults={
                            **dict(configuration.defaults),
                            "url_attempts_log": str(cell_attempts),
                        },
                        sites=configuration.sites,
                    )
                    meta_sink: list[ScrapeRunMeta] = []
                    added = run_scrape(
                        cell_config,
                        since=w_since,
                        until=w_until,
                        site_key=site_key,
                        use_state=False,
                        run_meta_sink=meta_sink,
                    )
                    entry["status"] = "ok"
                    entry["added_rows"] = added
                    if meta_sink:
                        entry["run_meta"] = meta_sink[-1].to_json()
                    meta = meta_sink[-1] if meta_sink else None
                    disc = meta.discovery if meta else None
                    entry["coverage_status"] = matrix_coverage_status(
                        run_meta=meta,
                        cell_error=None,
                        playwright_skipped=False,
                        discovery=disc,
                        cell_until=w_until,
                    )
                    if meta and meta.url_outcomes:
                        entry["url_outcomes"] = dict(meta.url_outcomes)
                    if meta and meta.discovery:
                        entry["discovery"] = dict(meta.discovery)
                except Exception as exc:
                    entry["status"] = "error"
                    entry["error"] = str(exc)
                    entry["coverage_status"] = matrix_coverage_status(
                        run_meta=None,
                        cell_error=str(exc),
                        playwright_skipped=False,
                    )
                    exit_code = 1
                log.append(entry)
                (reports_dir / f"{site_key}_{w_since}_{w_until}.json").write_text(
                    json.dumps(entry, indent=2),
                    encoding="utf-8",
                )
                append_attempt_log(attempts_path, entry)
    finally:
        try:
            partial = {
                "run_id": args.run_id,
                "backlog_job_id": args.backlog_job_id,
                "collection_attempt_id": args.collection_attempt_id,
                "generated_at": datetime.now(timezone.utc).isoformat(),
                "windows": len(windows),
                "sites": len(sites),
                "cells_planned": matrix_cells_planned,
                "cells_executed_this_run": len(log),
                "matrix_scope": {
                    "since": matrix_since,
                    "until": matrix_until,
                    "sites": matrix_sites,
                    "windows": len(matrix_windows),
                },
                "entries": log,
            }
            operational_this_run = summarize_operational(
                log,
                cells_planned=matrix_cells_planned,
            )
            existing = _load_existing_summary(summary_path)
            summary = merge_matrix_summaries(existing, partial)
            merged_entries = summary.get("entries") or []
            summary["operational_this_run"] = operational_this_run
            summary["operational"] = summarize_operational_with_state(
                merged_entries,
                cells_planned=int(summary.get("cells_planned") or matrix_cells_planned),
            )
            atomic_write_json(summary_path, summary)
            planned, finished = _planned_cells(sites, windows, completed, log)
            op = summary.get("operational") or {}
            sci_incomplete = int(op.get("cells_discovery_incomplete", 0))
            cell_errors = any(e.get("status") == "error" for e in log)
            scope_logged = int(op.get("cells_logged", 0))
            scope_planned = int(op.get("cells_planned_scope") or summary.get("cells_planned") or 0)
            summary["certification_scope"] = {
                "mode": args.exit_mode,
                "call_sites": sites,
                "call_windows": len(windows),
                "matrix_scope": summary.get("matrix_scope"),
            }
            if args.exit_mode == "strict":
                if finished < planned or cell_errors or sci_incomplete > 0:
                    exit_code = max(exit_code, 1)
                if scope_planned and scope_logged < scope_planned:
                    exit_code = max(exit_code, 1)
                hist_errors = any(
                    e.get("status") == "error" for e in (summary.get("entries") or [])
                )
                if hist_errors:
                    exit_code = max(exit_code, 1)
            elif cell_errors:
                exit_code = max(exit_code, 1)
            summary["exit_mode"] = args.exit_mode
            summary["process_exit_code"] = exit_code
            atomic_write_json(summary_path, summary)
            print(summary_path, "cells=", summary.get("cells_logged"), "exit=", exit_code)
        finally:
            release_run_lock(lock)

    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())