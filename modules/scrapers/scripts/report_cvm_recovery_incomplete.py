"""Relatório JSON — lacunas CVM/RI ``recovery_incomplete`` e documentos pendentes."""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from modules.scrapers import PROJECT_ROOT


def _matrix_sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--matrix-json",
        type=Path,
        default=PROJECT_ROOT
        / "docs/research_trail/global_coverage_matrix_b19_recoleta_20261208_164431.json",
    )
    parser.add_argument(
        "--json-out",
        type=Path,
        default=PROJECT_ROOT
        / "docs/research_trail/cvm_recovery_incomplete_months_b20.json",
    )
    parser.add_argument("--wave", default="B20")
    args = parser.parse_args()
    matrix = json.loads(args.matrix_json.read_text(encoding="utf-8"))
    matrix_sha = _matrix_sha(args.matrix_json)
    cells = matrix.get("cells") or []

    def _pending_for_source(source: str) -> list[dict]:
        out: list[dict] = []
        for cell in cells:
            if str(cell.get("source") or "") != source:
                continue
            if str(cell.get("consolidated_state") or "") != "recovery_incomplete":
                continue
            out.append(
                {
                    "source": cell.get("source"),
                    "year": cell.get("year"),
                    "month": cell.get("month"),
                    "window_since": cell.get("since") or cell.get("window_since"),
                    "window_until": cell.get("until") or cell.get("window_until"),
                    "record_count": cell.get("record_count"),
                    "added_rows": cell.get("added_rows"),
                    "preferred_run_id": cell.get("preferred_run_id")
                    or cell.get("last_run_id"),
                    "last_coverage_status": cell.get("last_coverage_status"),
                    "pending_document_level": cell.get("recovery_notes")
                    or cell.get("pending_documents"),
                }
            )
        return out

    cvm_pending = _pending_for_source("cvm_ipe")
    ri_pending = _pending_for_source("sabesp_ri")
    payload = {
        "schema_version": "cvm_recovery_incomplete_report_v2",
        "wave": args.wave,
        "generated_at": datetime.now(ZoneInfo("America/Sao_Paulo")).isoformat(),
        "matrix_source": args.matrix_json.relative_to(PROJECT_ROOT).as_posix(),
        "matrix_sha256": matrix_sha,
        "recovery_incomplete_month_count": {
            "cvm_ipe": len(cvm_pending),
            "sabesp_ri": len(ri_pending),
        },
        "pending_documents_by_month": {
            "cvm_ipe": cvm_pending,
            "sabesp_ri": ri_pending,
        },
        "notes": [
            "record_count: linhas no CSV canônico da célula; added_rows: delta da rodada.",
            "Documentos pendentes individuais exigem sidecar/catálogo por protocolo.",
        ],
    }
    args.json_out.parent.mkdir(parents=True, exist_ok=True)
    args.json_out.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print(
        json.dumps(
            {
                "cvm_months": len(cvm_pending),
                "ri_months": len(ri_pending),
                "out": args.json_out.as_posix(),
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())