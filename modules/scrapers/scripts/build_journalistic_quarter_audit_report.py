#!/usr/bin/env python3
"""Auditoria CSV lógica de runs jornalísticas por trimestre."""

from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from modules.scrapers import PROJECT_ROOT
from modules.scrapers.campaign.csv_run_audit import audit_run

_QUARTER_WINDOWS = {
    "2023-Q1": ("2023-01-01", "2023-03-31"),
    "2023-Q4": ("2023-10-01", "2023-12-31"),
}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--quarter", choices=sorted(_QUARTER_WINDOWS), required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    since, until = _QUARTER_WINDOWS[args.quarter]
    backlog = json.loads(
        (
            PROJECT_ROOT
            / "data/campaigns/sabesp_expansao_2026/operational/historical_collection_backlog.json"
        ).read_text(encoding="utf-8")
    )
    sources = ("infomoney", "money_times", "exame")
    runs: list[dict] = []
    for src in sources:
        job_id = f"{src}::{args.quarter}"
        job = next((j for j in backlog.get("jobs") or [] if j.get("job_id") == job_id), None)
        if not job:
            runs.append({"source": src, "error": "job_not_in_backlog"})
            continue
        run_id = str(job.get("run_id") or "")
        aud = audit_run(
            campaign_id="sabesp_expansao_2026",
            run_id=run_id,
            source=src,
            since=since,
            until=until,
        )
        aud["coverage_state"] = job.get("coverage_state")
        aud["execution_state"] = job.get("execution_state")
        runs.append(aud)
    payload = {
        "schema_version": "journalistic_quarter_audit_v1",
        "generated_at": datetime.now(ZoneInfo("America/Sao_Paulo")).isoformat(),
        "quarter": args.quarter,
        "window": {"since": since, "until": until},
        "runs": runs,
        "summary_table": [
            {
                "source": r.get("source"),
                "run_id": r.get("run_id"),
                "logical_records": r.get("logical_records"),
                "distinct_ids": r.get("distinct_ids"),
                "distinct_text_sha256": r.get("distinct_text_sha256"),
                "coverage_state": r.get("coverage_state"),
            }
            for r in runs
        ],
    }
    out = PROJECT_ROOT / args.out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(out)
    print(json.dumps(payload["summary_table"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())