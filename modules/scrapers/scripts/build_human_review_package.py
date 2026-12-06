"""Pacote de revisão humana (metadados, sem texto integral)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from modules.scrapers import PROJECT_ROOT


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--inventory", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    inv = json.loads((PROJECT_ROOT / args.inventory).read_text(encoding="utf-8"))
    tasks: list[dict] = []
    for section in ("development", "acceptance_candidates"):
        for row in inv.get(section) or []:
            if row.get("human_review") != "required_editorial":
                continue
            tasks.append(
                {
                    "id": row["id"],
                    "source": row["source"],
                    "url": row["url"],
                    "benchmark_set": row.get("benchmark_set"),
                    "exposure": row.get("exposure"),
                    "task_types": [
                        "editorial_completeness",
                        "pertinence_substantive",
                        "access_verification",
                    ],
                    "structural_extraction": row.get("structural_extraction"),
                    "editorial_triage": row.get("editorial_completeness"),
                    "pertinence_state": row.get("pertinence_state"),
                    "risks": row.get("editorial_risks"),
                }
            )
    payload = {
        "schema_version": "human_review_package_v1",
        "tasks": tasks,
        "counts_by_source": {},
    }
    for task in tasks:
        src = task["source"]
        payload["counts_by_source"][src] = payload["counts_by_source"].get(src, 0) + 1
    args.out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(payload["counts_by_source"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())