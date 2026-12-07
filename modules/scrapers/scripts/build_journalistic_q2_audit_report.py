#!/usr/bin/env python3
"""Relatório consolidado das runs jornalísticas 2023-Q2 (B.8)."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from modules.scrapers import PROJECT_ROOT
from modules.scrapers.campaign.csv_run_audit import audit_run

_RUNS = (
    ("infomoney", "wave_b_backlog_infomoney_2023q2_20261206"),
    ("money_times", "wave_b_backlog_money_times_2023q2_20261206"),
    ("exame", "wave_b_backlog_exame_2023q2_20261206"),
)
_SINCE = "2023-04-01"
_UNTIL = "2023-06-30"


def main() -> int:
    runs = [
        audit_run(
            campaign_id="sabesp_expansao_2026",
            run_id=run_id,
            source=source,
            since=_SINCE,
            until=_UNTIL,
        )
        for source, run_id in _RUNS
    ]
    payload = {
        "schema_version": "journalistic_q2_audit_bundle_v1",
        "generated_at": datetime.now(ZoneInfo("America/Sao_Paulo")).isoformat(),
        "window": {"since": _SINCE, "until": _UNTIL},
        "runs": runs,
        "summary_table": [
            {
                "source": r["source"],
                "physical_lines_nonempty": r.get("physical_lines_nonempty"),
                "logical_records": r.get("logical_records"),
                "distinct_ids": r.get("distinct_ids"),
                "distinct_urls_normalized": r.get("distinct_urls_normalized"),
                "distinct_text_sha256": r.get("distinct_text_sha256"),
                "invalid_row_reports": r.get("invalid_row_reports"),
                "out_window_count": r.get("out_window_count"),
            }
            for r in runs
        ],
    }
    out = PROJECT_ROOT / "docs/research_trail/audit_journalistic_2023q2_b8_20261207.json"
    out.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(out)
    print(json.dumps(payload["summary_table"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())