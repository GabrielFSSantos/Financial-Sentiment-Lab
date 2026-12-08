"""Relatório JSON — meses CVM ``recovery_incomplete`` na matriz recoleta B11."""

from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from modules.scrapers import PROJECT_ROOT


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--matrix-json",
        type=Path,
        default=PROJECT_ROOT
        / "docs/research_trail/global_coverage_matrix_b18_recoleta_20261208_155233.json",
    )
    parser.add_argument(
        "--json-out",
        type=Path,
        default=PROJECT_ROOT
        / "docs/research_trail/cvm_recovery_incomplete_months_b19.json",
    )
    args = parser.parse_args()
    matrix = json.loads(args.matrix_json.read_text(encoding="utf-8"))
    rows = [
        cell
        for cell in matrix.get("cells") or []
        if str(cell.get("source") or "") == "cvm_ipe"
        and str(cell.get("consolidated_state") or "") == "recovery_incomplete"
    ]
    pending_docs = []
    for cell in rows:
        pending_docs.append(
            {
                "source": cell.get("source"),
                "year": cell.get("year"),
                "month": cell.get("month"),
                "since": cell.get("since"),
                "until": cell.get("until"),
                "record_count": cell.get("record_count"),
                "last_run_id": cell.get("last_run_id"),
                "last_coverage_status": cell.get("last_coverage_status"),
            }
        )
    payload = {
        "schema_version": "cvm_recovery_incomplete_report_v1",
        "wave": "B19",
        "generated_at": datetime.now(ZoneInfo("America/Sao_Paulo")).isoformat(),
        "matrix_source": args.matrix_json.relative_to(PROJECT_ROOT).as_posix(),
        "recovery_incomplete_month_count": len(pending_docs),
        "pending_documents_by_month": pending_docs,
    }
    args.json_out.parent.mkdir(parents=True, exist_ok=True)
    args.json_out.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"count": len(pending_docs), "out": args.json_out.as_posix()}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())