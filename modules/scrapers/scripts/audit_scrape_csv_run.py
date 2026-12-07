#!/usr/bin/env python3
"""Auditoria reproduzível de CSV de uma run de scrape."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from modules.scrapers.campaign.csv_run_audit import audit_run


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--run-id", required=True)
    p.add_argument("--source", required=True)
    p.add_argument("--since", required=True)
    p.add_argument("--until", required=True)
    p.add_argument("--campaign-id", default="sabesp_expansao_2026")
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    report = audit_run(
        campaign_id=args.campaign_id,
        run_id=args.run_id,
        source=args.source,
        since=args.since,
        until=args.until,
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(args.out)
    print(
        json.dumps(
            {k: report[k] for k in ("logical_records", "distinct_ids", "physical_lines_nonempty") if k in report},
            indent=2,
        )
    )
    return 0 if "error" not in report else 2


if __name__ == "__main__":
    raise SystemExit(main())