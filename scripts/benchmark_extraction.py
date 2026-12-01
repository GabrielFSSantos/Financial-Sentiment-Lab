#!/usr/bin/env python3
"""Benchmark de extração editorial (fixtures offline; DR-034)."""

from __future__ import annotations

import argparse
from pathlib import Path

from modules.scrapers.core.html import extract_paragraphs, extract_title, parse_html


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("html_path", type=Path)
    p.add_argument("--selector", default="article p, .content-text__container p")
    args = p.parse_args()
    html = args.html_path.read_text(encoding="utf-8")
    soup = parse_html(html)
    title = extract_title(soup) or ""
    body = extract_paragraphs(soup, args.selector)
    print(f"titulo_len={len(title)} body_len={len(body)} title_eq_body={title.strip() == body.strip()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())