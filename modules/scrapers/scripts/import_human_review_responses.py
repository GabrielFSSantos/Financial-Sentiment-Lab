#!/usr/bin/env python3
"""Valida importação de respostas do instrumento de revisão humana."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from modules.scrapers import PROJECT_ROOT
from modules.scrapers.human_review.contracts import (
    IMMUTABLE_EXPORT_KEYS,
    TASK_CONTRACTS,
    completion_state,
    task_kind_for,
)

_RESPONSE_ONLY_KEYS = frozenset({"responses"}) | IMMUTABLE_EXPORT_KEYS | frozenset({"state"})


def _load_task_index(manifest: dict) -> dict[str, dict]:
    tasks = manifest.get("tasks") or []
    return {str(t["task_id"]): t for t in tasks if t.get("task_id")}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--responses", required=True, type=Path)
    parser.add_argument(
        "--instrument-manifest",
        default="docs/research_trail/human_review_instrument_manifest_b9_20261207.json",
        type=Path,
    )
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()

    payload = json.loads(args.responses.read_text(encoding="utf-8"))
    rows = payload.get("responses") or payload
    if not isinstance(rows, list):
        raise SystemExit("responses deve ser lista")

    inst_path = PROJECT_ROOT / args.instrument_manifest
    inst = json.loads(inst_path.read_text(encoding="utf-8"))
    protocol = inst.get("protocol_version")
    instrument = inst.get("instrument_version")
    task_index = _load_task_index(inst)
    if not task_index:
        raise SystemExit("manifesto sem lista tasks — gere instrumento B.10+")

    validated: list[dict] = []
    errors: list[str] = []
    seen_ids: set[str] = set()

    for i, row in enumerate(rows):
        tid = str(row.get("id") or "").strip()
        if not tid:
            errors.append(f"linha {i}: id ausente")
            continue
        if tid in seen_ids:
            errors.append(f"{tid}: id duplicado no payload")
            continue
        seen_ids.add(tid)
        if row.get("protocol") and row.get("protocol") != protocol:
            errors.append(f"{tid}: protocol incompatível")
            continue
        if row.get("instrument") and row.get("instrument") != instrument:
            errors.append(f"{tid}: instrument incompatível")
            continue
        task_def = task_index.get(tid)
        if not task_def:
            errors.append(f"{tid}: tarefa desconhecida no manifesto")
            continue
        kind = str(row.get("task_kind") or task_def.get("task_kind") or "editorial_standard")
        if kind != task_def.get("task_kind"):
            errors.append(f"{tid}: task_kind incompatível")
            continue
        contract = TASK_CONTRACTS.get(kind, TASK_CONTRACTS["editorial_standard"])
        forbidden = {k for k in row if k not in contract["allowed_fields"] and k not in IMMUTABLE_EXPORT_KEYS}
        if forbidden - {"id"}:
            errors.append(f"{tid}: campos não permitidos: {sorted(forbidden)}")
        bind = str(task_def.get("binding_state") or "unknown")
        if bind in {"missing_capture", "conflicting_binding"}:
            state = "blocked"
            edits = {k: v for k, v in row.items() if k in contract["allowed_fields"]}
        else:
            edits = {k: v for k, v in row.items() if k in contract["allowed_fields"]}
            state = completion_state(task_kind=kind, responses=edits, bind_state=bind)
        validated.append(
            {
                "id": tid,
                "task_kind": kind,
                "binding_state": bind,
                "state": state,
                "responses": edits,
            }
        )

    report = {
        "schema_version": "human_review_import_v2",
        "instrument_manifest": inst_path.relative_to(PROJECT_ROOT).as_posix(),
        "n_validated": len(validated),
        "n_errors": len(errors),
        "errors": errors,
        "records": validated,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"validated": len(validated), "errors": len(errors)}, indent=2))
    return 0 if not errors else 2


if __name__ == "__main__":
    raise SystemExit(main())