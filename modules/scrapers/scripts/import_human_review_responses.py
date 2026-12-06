"""Valida importação de respostas do instrumento de revisão humana."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from modules.scrapers import PROJECT_ROOT

_ALLOWED_FIELDS = frozenset(
    {
        "identity_confirmed",
        "editorial_complete",
        "pertinence",
        "access",
        "date_confirmed",
        "issues",
        "notes",
        "reviewer",
    }
)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--responses", required=True, type=Path)
    parser.add_argument(
        "--instrument-manifest",
        default="docs/research_trail/human_review_instrument_manifest_20261212.json",
        type=Path,
    )
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()

    payload = json.loads(args.responses.read_text(encoding="utf-8"))
    rows = payload.get("responses") or payload
    if not isinstance(rows, list):
        raise SystemExit("responses deve ser lista")
    inst = json.loads((PROJECT_ROOT / args.instrument_manifest).read_text(encoding="utf-8"))
    protocol = inst.get("protocol_version")
    instrument = inst.get("instrument_version")

    validated: list[dict] = []
    errors: list[str] = []
    for i, row in enumerate(rows):
        if not row.get("id"):
            errors.append(f"linha {i}: id ausente")
            continue
        if row.get("protocol") and row.get("protocol") != protocol:
            errors.append(f"{row['id']}: protocol incompatível")
            continue
        if row.get("instrument") and row.get("instrument") != instrument:
            errors.append(f"{row['id']}: instrument incompatível")
            continue
        edits = {k: v for k, v in row.items() if k in _ALLOWED_FIELDS}
        if not any(str(v).strip() for v in edits.values()):
            state = "not_started"
        elif all(str(edits.get(f, "")).strip() for f in ("identity_confirmed", "editorial_complete", "pertinence")):
            state = "complete"
        else:
            state = "draft"
        validated.append({"id": row["id"], "state": state, "responses": edits})

    report = {
        "schema_version": "human_review_import_v1",
        "n_validated": len(validated),
        "n_errors": len(errors),
        "errors": errors,
        "records": validated,
    }
    args.out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"validated": len(validated), "errors": len(errors)}, indent=2))
    return 0 if not errors else 2


if __name__ == "__main__":
    raise SystemExit(main())