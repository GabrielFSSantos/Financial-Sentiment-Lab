"""CLI: famílias CVM–RI."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from modules.scrapers.benchmark.families import reconcile_cvm_ri_families


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    payload = reconcile_cvm_ri_families()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(payload.get("verified_audit_pairs", []), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())