#!/usr/bin/env python3
"""Executa células mensais explícitas do piloto (meses esparsos no YAML)."""

from __future__ import annotations

import argparse
import calendar
import json
import subprocess
import sys
from datetime import date
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[3]


def _month_bounds(ym: str) -> tuple[str, str]:
    y, m = map(int, ym.split("-"))
    last = calendar.monthrange(y, m)[1]
    return date(y, m, 1).isoformat(), date(y, m, last).isoformat()


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--config", required=True, help="YAML com sites e pilot_months")
    p.add_argument("--run-id", required=True)
    p.add_argument("--dry-run", action="store_true")
    args = p.parse_args()
    cfg_path = ROOT / args.config
    raw = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
    months: list[str] = list(raw.get("pilot_months") or [])
    sites: list[str] = list(raw.get("sites") or [])
    if not months or not sites:
        print("pilot_months e sites obrigatórios no YAML", file=sys.stderr)
        return 1
    py = ROOT / "venv/bin/python"
    if not py.is_file():
        py = Path(sys.executable)
    log: list[dict] = []
    exit_code = 0
    for ym in months:
        since, until = _month_bounds(ym)
        for site in sites:
            cmd = [
                str(py),
                "-m",
                "modules.scrapers.cli.collect_matrix",
                "--config",
                str(cfg_path),
                "--run-id",
                args.run_id,
                "--site",
                site,
                "--since",
                since,
                "--until",
                until,
            ]
            if args.dry_run:
                print("DRY", " ".join(cmd))
                log.append({"month": ym, "site": site, "since": since, "until": until, "dry_run": True})
                continue
            proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
            entry = {
                "month": ym,
                "site": site,
                "since": since,
                "until": until,
                "returncode": proc.returncode,
                "stdout_tail": proc.stdout[-800:] if proc.stdout else "",
                "stderr_tail": proc.stderr[-400:] if proc.stderr else "",
            }
            log.append(entry)
            if proc.returncode != 0:
                exit_code = 1
            print(f"{ym} {site} rc={proc.returncode}")
    out = ROOT / "outputs/campaigns/sabesp_expansao_2026/scrape" / args.run_id / "pilot_spread_log.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"run_id": args.run_id, "entries": log}, indent=2), encoding="utf-8")
    print(out)
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())