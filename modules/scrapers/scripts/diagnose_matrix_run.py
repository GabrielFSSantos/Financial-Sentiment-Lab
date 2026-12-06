"""Diagnóstico tabular de matrix_summary (por célula)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("matrix_summary", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    data = json.loads(args.matrix_summary.read_text(encoding="utf-8"))
    rows: list[dict] = []
    for entry in data.get("entries") or []:
        disc = entry.get("discovery") or (entry.get("run_meta") or {}).get("discovery") or {}
        qp = disc.get("query_pages") or []
        rows.append(
            {
                "since": entry.get("since"),
                "until": entry.get("until"),
                "status": entry.get("status"),
                "added_rows": entry.get("added_rows"),
                "coverage": entry.get("coverage_status"),
                "urls_found": disc.get("urls_found"),
                "query_pages_n": len(qp),
                "query_pages": qp,
                "stop_reason": disc.get("stop_reason"),
            }
        )
    payload = {
        "run_id": data.get("run_id"),
        "operational": data.get("operational"),
        "diagnosis": rows,
        "cause_hint": (
            "zero_hits_stage_A"
            if all((r.get("urls_found") or 0) == 0 for r in rows)
            else "mixed"
        ),
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"wrote {args.out} cells={len(rows)} hint={payload['cause_hint']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())