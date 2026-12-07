"""Resolução de entradas versionadas para materialização P8."""

from __future__ import annotations

import csv
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

from modules.scrapers import PROJECT_ROOT


def _load_csv(path: Path) -> list[dict[str, str]]:
    try:
        csv.field_size_limit(min(sys.maxsize, 10_000_000))
    except OverflowError:
        csv.field_size_limit(10_000_000)
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def sha_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_build_inputs(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("schema_version") != "p8_build_inputs_v1":
        raise ValueError(f"schema não suportado: {data.get('schema_version')}")
    return data


def resolve_input_entry(spec: dict[str, Any], *, campaign: str) -> dict[str, Any]:
    run_id = str(spec["run_id"])
    source = str(spec["source"])
    csv_name = str(spec.get("csv_basename") or f"{source}.csv")
    run_root = PROJECT_ROOT / f"data/campaigns/{campaign}/scrapers/runs/{run_id}"
    csv_path = run_root / "raw" / csv_name
    matrix_path = PROJECT_ROOT / f"outputs/campaigns/{campaign}/scrape/{run_id}/matrix_summary.json"
    run_manifest_path = run_root / "run_manifest.json"

    entry: dict[str, Any] = {
        "campaign_id": campaign,
        "run_id": run_id,
        "source": source,
        "period": spec.get("period"),
        "required": bool(spec.get("required", True)),
        "purpose": spec.get("purpose"),
        "csv_basename": csv_name,
        "csv_path": csv_path.relative_to(PROJECT_ROOT).as_posix() if csv_path.is_file() else None,
        "csv_sha256": sha_file(csv_path) if csv_path.is_file() else None,
        "run_manifest_exists": run_manifest_path.is_file(),
        "matrix_summary_path": matrix_path.relative_to(PROJECT_ROOT).as_posix() if matrix_path.is_file() else None,
    }
    matrix: dict[str, Any] = {}
    op: dict[str, Any] = {}
    err_cells: list[dict[str, Any]] = []
    if matrix_path.is_file():
        matrix = json.loads(matrix_path.read_text(encoding="utf-8"))
        entry["matrix_cells_planned"] = matrix.get("cells_planned")
        entry["matrix_cells_logged"] = matrix.get("cells_logged")
        op = matrix.get("operational") or {}
        entry["coverage_operational_state"] = op.get("state")
        entry["cells_discovery_incomplete"] = op.get("cells_discovery_incomplete")
        err_cells = [e for e in matrix.get("entries") or [] if e.get("status") == "error"]
        entry["cells_error_count"] = len(err_cells)

    if not csv_path.is_file():
        entry["state"] = "missing_input"
    elif not run_manifest_path.is_file():
        entry["state"] = "metadata_incomplete"
        entry["row_count"] = 0
    elif not matrix_path.is_file():
        entry["state"] = "metadata_incomplete"
        entry["row_count"] = len(_load_csv(csv_path)) if csv_path.is_file() else 0
    else:
        entry["row_count"] = len(_load_csv(csv_path))
        if err_cells:
            entry["state"] = "coverage_partial"
        elif op.get("cells_discovery_incomplete"):
            entry["state"] = "coverage_partial"
        elif entry.get("coverage_operational_state") not in (
            None,
            "complete_for_defined_routes",
        ):
            entry["state"] = "coverage_partial"
        else:
            entry["state"] = "eligible_for_provisional_build"

    entry["input_key"] = f"{run_id}::{source}::{csv_name}"
    return entry


def resolve_all_inputs(manifest: dict[str, Any]) -> list[dict[str, Any]]:
    campaign = str(manifest.get("campaign_id") or "sabesp_expansao_2026")
    return [resolve_input_entry(spec, campaign=campaign) for spec in manifest.get("inputs") or []]