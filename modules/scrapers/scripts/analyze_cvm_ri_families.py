"""Compara famílias documentais CVM × RI (piloto expansão)."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path

from modules.scrapers import PROJECT_ROOT


def _norm_text(text: str) -> str:
    collapsed = re.sub(r"\s+", " ", (text or "").strip().lower())
    return collapsed


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--campaign", default="sabesp_expansao_2026")
    parser.add_argument("--window-since", default="2024-01-01")
    parser.add_argument("--window-until", default="2024-03-31")
    parser.add_argument(
        "--out",
        type=Path,
        default=PROJECT_ROOT / "docs/research_trail/cvm_ri_families_sample.json",
    )
    args = parser.parse_args()

    from modules.scrapers.config.loader import load_scrapers_configuration
    from modules.scrapers.pipeline.runner import import_scraper

    cfg = load_scrapers_configuration(
        project_root=PROJECT_ROOT,
        config_path=PROJECT_ROOT / "configs/scrapers_expansion.yaml",
    )
    docs: list[dict] = []
    for key in ("cvm_ipe", "sabesp_ri"):
        site = next(s for s in cfg.sites if s.key == key)
        scraper = import_scraper(site.adapter)(cfg, site)
        for row in scraper.scrape(since=args.window_since, until=args.window_until):
            body = row.get("noticia", "")
            docs.append(
                {
                    "source": key,
                    "id": row.get("id"),
                    "data": row.get("data"),
                    "titulo": row.get("titulo"),
                    "url": row.get("url"),
                    "text_sha256": hashlib.sha256(body.encode()).hexdigest(),
                    "text_norm_prefix": _norm_text(body)[:240],
                }
            )

    families: list[dict] = []
    for i, left in enumerate(docs):
        for right in docs[i + 1 :]:
            if left["source"] == right["source"]:
                continue
            same_hash = left["text_sha256"] == right["text_sha256"]
            same_prefix = left["text_norm_prefix"] == right["text_norm_prefix"]
            if same_hash or same_prefix:
                families.append(
                    {
                        "match": "text_hash" if same_hash else "norm_prefix",
                        "cvm" if left["source"] == "cvm_ipe" else "ri": left,
                        "ri" if right["source"] == "sabesp_ri" else "cvm": right,
                    }
                )

    payload = {
        "window": {"since": args.window_since, "until": args.window_until},
        "documents": docs,
        "families": families,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"wrote {args.out} docs={len(docs)} families={len(families)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())