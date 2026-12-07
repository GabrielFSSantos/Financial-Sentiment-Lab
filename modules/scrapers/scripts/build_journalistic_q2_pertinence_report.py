#!/usr/bin/env python3
"""Pertinência automatizada das runs jornalísticas 2023-Q2 (triagem, não rotulação humana)."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from modules.scrapers import PROJECT_ROOT
from modules.scrapers.campaign.csv_run_audit import audit_csv_file, resolve_run_csv
from modules.scrapers.campaign.target_pertinence import classify_sabesp_campaign_row
from modules.scrapers.schema.csv import read_csv


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--out",
        type=Path,
        default=PROJECT_ROOT / "docs/research_trail/pertinence_journalistic_2023q2_b9_20261207.json",
    )
    args = parser.parse_args()
    if args.out.exists():
        raise SystemExit(f"recusa sobrescrever relatório existente: {args.out}")

    runs = [
        ("infomoney", "wave_b_backlog_infomoney_2023q2_20261206", "2023-04-01", "2023-06-30"),
        ("money_times", "wave_b_backlog_money_times_2023q2_20261206", "2023-04-01", "2023-06-30"),
        ("exame", "wave_b_backlog_exame_2023q2_20261206", "2023-04-01", "2023-06-30"),
    ]
    campaign = "sabesp_expansao_2026"
    by_source: list[dict] = []
    for source, run_id, since, until in runs:
        path = resolve_run_csv(campaign_id=campaign, run_id=run_id, source=source)
        audit = audit_csv_file(path, window_since=since, window_until=until)
        rows = read_csv(path)
        bucket: Counter[str] = Counter()
        samples: list[dict] = []
        for row in rows:
            body = str(row.get("noticia") or row.get("body") or "")
            cls = classify_sabesp_campaign_row(empresa=str(row.get("empresa") or ""), body=body)
            bucket[cls["pertinence_disposition"]] += 1
            if len(samples) < 5:
                samples.append(
                    {
                        "id": row.get("id"),
                        "empresa": row.get("empresa"),
                        "disposition": cls["pertinence_disposition"],
                        "review_bucket": cls["review_bucket"],
                    }
                )
        by_source.append(
            {
                "source": source,
                "run_id": run_id,
                "logical_records": audit.get("logical_records"),
                "pertinence_counts": dict(bucket),
                "sample_dispositions": samples,
            }
        )
    payload = {
        "schema_version": "journalistic_pertinence_audit_v1",
        "generated_at": datetime.now(ZoneInfo("America/Sao_Paulo")).isoformat(),
        "automated_only": True,
        "sources": by_source,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())