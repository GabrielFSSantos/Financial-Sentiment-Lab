"""Manifesto de hashes para run candidata provisória."""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from modules.scrapers import PROJECT_ROOT


def _sha(path: Path) -> str | None:
    if not path.is_file():
        return None
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--campaign", default="sabesp_expansao_2026")
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()

    run_root = PROJECT_ROOT / f"data/campaigns/{args.campaign}/scrapers/runs/{args.run_id}"
    reports = PROJECT_ROOT / f"outputs/campaigns/{args.campaign}/scrape/{args.run_id}"
    artifacts: list[dict] = []
    for path in sorted(run_root.rglob("*")):
        if path.is_file() and path.suffix in {".csv", ".json", ".jsonl"}:
            artifacts.append(
                {
                    "path": path.relative_to(PROJECT_ROOT).as_posix(),
                    "sha256": _sha(path),
                    "bytes": path.stat().st_size,
                }
            )
    matrix = reports / "matrix_summary.json"
    payload = {
        "schema_version": "provisional_run_manifest_v1",
        "generated_at": datetime.now(ZoneInfo("America/Sao_Paulo")).isoformat(),
        "run_id": args.run_id,
        "campaign": args.campaign,
        "matrix_summary_sha256": _sha(matrix),
        "matrix_summary_exists": matrix.is_file(),
        "artifacts": artifacts,
        "promote_automatically": False,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print(args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())