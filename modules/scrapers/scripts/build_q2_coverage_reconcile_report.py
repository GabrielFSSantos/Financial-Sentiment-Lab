#!/usr/bin/env python3
"""Reconciliação backlog × matriz para células 2023-Q2 das três fontes estáveis."""

from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from modules.scrapers import PROJECT_ROOT
from modules.scrapers.scripts.historical_collection_backlog import assess_run_coverage


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--out",
        type=Path,
        default=PROJECT_ROOT / "docs/research_trail/coverage_reconcile_q2_b9_20261207.json",
    )
    args = parser.parse_args()
    if args.out.exists():
        raise SystemExit(f"recusa sobrescrever: {args.out}")

    months = [
        ("infomoney", "2023-04-01", "2023-04-30"),
        ("infomoney", "2023-05-01", "2023-05-31"),
        ("infomoney", "2023-06-01", "2023-06-30"),
        ("money_times", "2023-04-01", "2023-04-30"),
        ("money_times", "2023-05-01", "2023-05-31"),
        ("money_times", "2023-06-01", "2023-06-30"),
        ("exame", "2023-04-01", "2023-04-30"),
        ("exame", "2023-05-01", "2023-05-31"),
        ("exame", "2023-06-01", "2023-06-30"),
    ]
    run_by_source = {
        "infomoney": "wave_b_backlog_infomoney_2023q2_20261206",
        "money_times": "wave_b_backlog_money_times_2023q2_20261206",
        "exame": "wave_b_backlog_exame_2023q2_20261206",
    }
    rows = []
    for source, since, until in months:
        run_id = run_by_source[source]
        job_cov = assess_run_coverage(
            run_id=run_id, source=source, since=since, until=until, exit_code=0
        )
        rows.append(
            {
                "source": source,
                "month_since": since,
                "month_until": until,
                "run_id": run_id,
                "reconciled_coverage": job_cov["coverage_state"],
                "operational_disposition": job_cov["operational_disposition"],
                "matrix_b8_expected": "complete_for_defined_routes",
            }
        )
    payload = {
        "schema_version": "coverage_reconcile_q2_v1",
        "generated_at": datetime.now(ZoneInfo("America/Sao_Paulo")).isoformat(),
        "note": "Células derivadas do mesmo run trimestral; agregado reconciliado por células no job.",
        "cells": rows,
    }
    args.out.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())