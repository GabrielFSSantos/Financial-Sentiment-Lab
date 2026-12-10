#!/usr/bin/env python3
"""Fila documental CVM/RI a partir de runs, sidecars e matriz de cobertura."""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from modules.scrapers import PROJECT_ROOT
from modules.scrapers.benchmark.cvm_sidecar_evidence import load_cvm_sidecar_index
from modules.datasets.p8_ri_evidence import load_ri_sidecar_index
from modules.scrapers.campaign.loader import read_run_manifest


def _sha256(path: Path) -> str | None:
    if not path.is_file():
        return None
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _documents_for_run(
    run_id: str,
    *,
    cvm_index: dict,
    ri_index: dict,
) -> list[dict[str, Any]]:
    run_dir = PROJECT_ROOT / f"data/campaigns/sabesp_expansao_2026/scrapers/runs/{run_id}"
    manifest = read_run_manifest(run_dir) or {}
    source = str(manifest.get("planned_sites") or manifest.get("matrix_sites") or ["cvm_ipe"])[0]
    if isinstance(manifest.get("planned_sites"), list) and manifest["planned_sites"]:
        source = str(manifest["planned_sites"][0])
    docs: list[dict[str, Any]] = []
    if source == "cvm_ipe":
        for key, metas in cvm_index.items():
            for meta in metas:
                if str(meta.get("_sidecar_run_id") or "") != run_id:
                    continue
                pdf_path = Path(str(meta.get("pdf_path") or ""))
                docs.append(
                    {
                        "source": "cvm_ipe",
                        "stable_id": key,
                        "protocol": meta.get("protocol"),
                        "url": meta.get("url"),
                        "publication_date": meta.get("publication_date"),
                        "original_run_id": run_id,
                        "raw_sha256": _sha256(pdf_path) if pdf_path.is_file() else None,
                        "failure_reason": meta.get("integrity_status") or meta.get("structural_status"),
                        "extraction_status": meta.get("text_extraction_status"),
                        "page_count": meta.get("page_count"),
                        "scanned_pages": meta.get("scanned_pages"),
                        "ocr_required": meta.get("ocr_required"),
                        "previous_attempts": meta.get("attempt_count"),
                        "proposed_recovery": meta.get("recovery_hint") or "directed_protocol",
                        "current_disposition": meta.get("disposition") or "recovery_incomplete",
                    }
                )
    elif source == "sabesp_ri":
        for rid, meta in ri_index.items():
            if str(meta.get("_sidecar_run_id") or "") != run_id:
                continue
            doc_path = Path(str(meta.get("document_path") or ""))
            docs.append(
                {
                    "source": "sabesp_ri",
                    "stable_id": rid,
                    "protocol": meta.get("protocol"),
                    "url": meta.get("url"),
                    "publication_date": meta.get("publication_date"),
                    "original_run_id": run_id,
                    "raw_sha256": _sha256(doc_path) if doc_path.is_file() else None,
                    "failure_reason": meta.get("integrity_status"),
                    "extraction_status": meta.get("text_extraction_status"),
                    "page_count": meta.get("page_count"),
                    "ocr_required": meta.get("ocr_required"),
                    "proposed_recovery": "ri_directed_fetch",
                    "current_disposition": meta.get("disposition") or "recovery_incomplete",
                }
            )
    return docs


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--matrix-json",
        type=Path,
        default=PROJECT_ROOT
        / "docs/research_trail/global_coverage_matrix_b35_recoleta_20261209_201726.json",
    )
    parser.add_argument("--wave", default="B36")
    parser.add_argument("--json-out", type=Path, default=None)
    args = parser.parse_args()
    matrix = json.loads(args.matrix_json.read_text(encoding="utf-8"))
    cells = matrix.get("cells") or []
    run_ids: set[str] = set()
    for cell in cells:
        if str(cell.get("consolidated_state") or "") != "recovery_incomplete":
            continue
        if str(cell.get("source") or "") not in {"cvm_ipe", "sabesp_ri"}:
            continue
        rid = str(cell.get("preferred_run_id") or cell.get("last_run_id") or "").strip()
        if rid:
            run_ids.add(rid)

    cvm_index = load_cvm_sidecar_index(campaign_id="sabesp_expansao_2026", run_ids=run_ids)
    ri_index = load_ri_sidecar_index(campaign_id="sabesp_expansao_2026", run_ids=run_ids)

    documents: list[dict[str, Any]] = []
    for rid in sorted(run_ids):
        documents.extend(_documents_for_run(rid, cvm_index=cvm_index, ri_index=ri_index))

    stamp = datetime.now(ZoneInfo("America/Sao_Paulo")).strftime("%Y%m%d")
    out = args.json_out or (
        PROJECT_ROOT / f"docs/research_trail/institutional_document_recovery_queue_b36_{stamp}.json"
    )
    payload = {
        "schema_version": "institutional_document_recovery_queue_v1",
        "wave": args.wave,
        "generated_at": datetime.now(ZoneInfo("America/Sao_Paulo")).isoformat(),
        "matrix_source": args.matrix_json.relative_to(PROJECT_ROOT).as_posix(),
        "runs_considered": sorted(run_ids),
        "document_count": len(documents),
        "documents": documents,
        "month_level_gap_note": "Meses recovery_incomplete podem agregar vários documentos ou nenhum identificado.",
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.exists() and out.stat().st_size > 0:
        raise SystemExit(f"refusing to overwrite: {out}")
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"out": str(out), "documents": len(documents)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())