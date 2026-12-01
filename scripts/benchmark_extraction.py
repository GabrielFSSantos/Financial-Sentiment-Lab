#!/usr/bin/env python3
"""Benchmark de extração editorial (fixtures offline; DR-034)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from modules.scrapers.benchmark.editorial import compare_fixture_html, pick_recommended


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("html_path", type=Path)
    p.add_argument("--selector", action="append", default=[])
    p.add_argument("--output", type=Path, default=None)
    args = p.parse_args()
    selectors: list[tuple[str, str]] = [
        ("default", "article p, .content-text__container p"),
    ]
    for raw in args.selector:
        if ":" in raw:
            label, sel = raw.split(":", 1)
            selectors.append((label.strip(), sel.strip()))
        else:
            selectors.append((f"custom_{len(selectors)}", raw))

    candidates = compare_fixture_html(args.html_path, selectors)
    report = {
        "html_path": str(args.html_path),
        "candidates": [c.to_dict() for c in candidates],
        "recommended": pick_recommended(candidates),
    }
    text = json.dumps(report, indent=2, ensure_ascii=False)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())