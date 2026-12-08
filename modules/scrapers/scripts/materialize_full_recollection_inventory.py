"""Materializa inventário exclusivo da recoleta full_recollection_b11."""

from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from modules.scrapers import PROJECT_ROOT
from modules.scrapers.recollection.inventory import (
    build_full_recollection_inventory,
    build_summary,
    render_quality_report_md,
)

_DEFAULT_BACKLOG = (
    PROJECT_ROOT
    / "data/campaigns/sabesp_expansao_2026/operational/historical_collection_backlog_full_b11.json"
)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--backlog", type=Path, default=_DEFAULT_BACKLOG)
    parser.add_argument("--collection-round", default="full_recollection_b11")
    parser.add_argument("--stamp", default=None, help="Sufixo YYYYMMDD_HHMMSS (default: agora)")
    parser.add_argument(
        "--wave",
        default="B16",
        help="Rótulo da onda para nomes padrão e relatório (ex.: B16, B.16).",
    )
    parser.add_argument(
        "--json-out",
        type=Path,
        default=None,
        help="Destino do inventário integral (default: docs/research_trail/...)",
    )
    parser.add_argument("--summary-out", type=Path, default=None)
    parser.add_argument("--quality-md-out", type=Path, default=None)
    parser.add_argument(
        "--include-running",
        action="store_true",
        help="Incluir jobs com execution_state=running (padrão: excluir).",
    )
    args = parser.parse_args()

    stamp = args.stamp or datetime.now(ZoneInfo("America/Sao_Paulo")).strftime("%Y%m%d_%H%M%S")
    wave_slug = str(args.wave).lower().replace(".", "")
    base = PROJECT_ROOT / "docs/research_trail"
    json_out = args.json_out or base / f"full_recollection_inventory_{wave_slug}_{stamp}.json"
    summary_out = (
        args.summary_out or base / f"full_recollection_inventory_summary_{wave_slug}_{stamp}.json"
    )
    quality_md = (
        args.quality_md_out or base / f"full_recollection_quality_report_{wave_slug}_{stamp}.md"
    )

    targets = (json_out, summary_out, quality_md)
    for path in targets:
        if path.exists() and path.stat().st_size > 0:
            raise SystemExit(f"recusa sobrescrever artefato existente: {path}")

    payload = build_full_recollection_inventory(
        backlog_path=args.backlog,
        collection_round=args.collection_round,
        exclude_running=not args.include_running,
    )
    summary = build_summary(payload)
    wave_label = str(args.wave)
    if wave_label.upper().startswith("B") and "." not in wave_label:
        wave_label = f"B.{wave_label.lstrip('Bb')}"
    md = render_quality_report_md(payload, wave=wave_label)

    for path, content in (
        (json_out, json.dumps(payload, ensure_ascii=False, indent=2) + "\n"),
        (summary_out, json.dumps(summary, ensure_ascii=False, indent=2) + "\n"),
        (quality_md, md + "\n"),
    ):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        print(path.resolve().relative_to(PROJECT_ROOT.resolve()))

    print(json.dumps(summary.get("totals", {}), indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())