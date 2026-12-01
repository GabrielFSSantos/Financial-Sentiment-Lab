"""Matriz fonte × mês para recoleta histórica (DR-034)."""

from __future__ import annotations

import argparse
import json
from calendar import monthrange
from datetime import date, datetime
from pathlib import Path

import yaml

from modules.scrapers import PROJECT_ROOT
from modules.scrapers.config.loader import load_scrapers_configuration
from modules.scrapers.pipeline.runner import run_scrape
from modules.scrapers.runtime.playwright_preflight import PlaywrightRuntimeError, run_playwright_smoke
from modules.scrapers.schema.outcomes import append_attempt_log


def _site_uses_playwright(configuration, site_key: str) -> bool:
    for site in configuration.sites:
        if site.key == site_key:
            strat = str(site.scraping.get("search_strategy", "")).lower()
            return strat == "playwright"
    return False


def _month_windows(start: date, end: date) -> list[tuple[str, str]]:
    windows: list[tuple[str, str]] = []
    y, m = start.year, start.month
    while (y, m) <= (end.year, end.month):
        last = monthrange(y, m)[1]
        w_start = date(y, m, 1)
        w_end = date(y, m, last)
        if w_end < start:
            pass
        elif w_start > end:
            break
        else:
            s = max(w_start, start)
            e = min(w_end, end)
            windows.append((s.isoformat(), e.isoformat()))
        m += 1
        if m > 12:
            m = 1
            y += 1
    return windows


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Recoleta matriz mensal (sem state legado).")
    p.add_argument("--config", default="configs/campaigns/sabesp_scraper_validation/campaign.yaml")
    p.add_argument("--run-id", required=True)
    p.add_argument("--site", help="Rodar só um portal")
    p.add_argument("--dry-run", action="store_true")
    args = p.parse_args(argv)
    cfg_path = PROJECT_ROOT / args.config
    meta = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
    defaults = meta.get("run_defaults", {})
    since = defaults.get("since", "2022-05-02")
    until = defaults.get("until", "2024-04-30")
    sites = meta.get("sites") or []
    if args.site:
        sites = [args.site]
    start = date.fromisoformat(since)
    end = date.fromisoformat(until)
    windows = _month_windows(start, end)
    reports_dir = PROJECT_ROOT / meta.get("paths", {}).get("scrape_reports", "outputs/scrape") / args.run_id
    reports_dir.mkdir(parents=True, exist_ok=True)
    scrapers_yaml = PROJECT_ROOT / defaults.get("scrapers_config", "configs/scrapers.yaml")
    run_root = PROJECT_ROOT / meta.get("paths", {}).get("runs_root", "data/runs") / args.run_id
    run_root.mkdir(parents=True, exist_ok=True)
    overlay = yaml.safe_load(scrapers_yaml.read_text(encoding="utf-8"))
    overlay.setdefault("defaults", {})
    try:
        rel = run_root.relative_to(PROJECT_ROOT).as_posix()
    except ValueError:
        rel = f"data/runs/{args.run_id}"
    overlay["defaults"]["raw_dir"] = f"{rel}/raw"
    overlay["defaults"]["state_path"] = f"{rel}/.scrape_state.json"
    overlay["defaults"]["collection_mode"] = defaults.get("collection_mode", "strict")
    overlay_path = run_root / "scrapers_overlay.yaml"
    overlay_path.write_text(yaml.dump(overlay, allow_unicode=True), encoding="utf-8")
    configuration = load_scrapers_configuration(project_root=PROJECT_ROOT, config_path=overlay_path)
    playwright_sites = [s for s in sites if _site_uses_playwright(configuration, s)]
    playwright_blocked = False
    if playwright_sites and not args.dry_run:
        try:
            run_playwright_smoke()
        except PlaywrightRuntimeError as exc:
            playwright_blocked = True
            print(f"PLAYWRIGHT BLOQUEADO: {exc}", flush=True)
    log: list[dict] = []
    for site_key in sites:
        for w_since, w_until in windows:
            entry = {"site": site_key, "since": w_since, "until": w_until, "status": "pending"}
            if args.dry_run:
                entry["status"] = "dry_run"
                log.append(entry)
                continue
            if playwright_blocked and site_key in playwright_sites:
                entry["status"] = "skipped_playwright"
                entry["error"] = "playwright_preflight_failed"
                log.append(entry)
                append_attempt_log(run_root / "attempts.jsonl", entry)
                continue
            try:
                added = run_scrape(
                    configuration,
                    since=w_since,
                    until=w_until,
                    site_key=site_key,
                    use_state=False,
                )
                entry["status"] = "ok"
                entry["added_rows"] = added
            except Exception as exc:
                entry["status"] = "error"
                entry["error"] = str(exc)
            log.append(entry)
            (reports_dir / f"{site_key}_{w_since}_{w_until}.json").write_text(
                json.dumps(entry, indent=2),
                encoding="utf-8",
            )
            append_attempt_log(run_root / "attempts.jsonl", entry)
    summary = {
        "run_id": args.run_id,
        "generated_at": datetime.utcnow().isoformat() + "Z",
        "windows": len(windows),
        "sites": len(sites),
        "cells": len(log),
        "entries": log,
    }
    (reports_dir / "matrix_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(reports_dir / "matrix_summary.json", "cells=", len(log))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())