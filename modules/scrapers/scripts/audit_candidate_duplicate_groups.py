#!/usr/bin/env python3
"""Auditoria de duplicatas no universo candidato (reconciled_documents + corpo CSV)."""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from modules.scrapers import PROJECT_ROOT
from modules.scrapers.benchmark.cvm_sidecar_evidence import text_sha256_from_body
from modules.scrapers.campaign.csv_run_audit import resolve_run_csv
from modules.scrapers.schema.csv import read_csv


def _candidate_rows_from_inventory(inv: dict) -> list[dict]:
    rows: list[dict] = []
    for job in inv.get("jobs") or []:
        src = str(job.get("source") or "")
        reconciled = list((job.get("dedupe_merge") or {}).get("reconciled_documents") or [])
        for doc in reconciled:
            if str(doc.get("terminal_disposition") or "") != "eligible_proven":
                continue
            rid = str(doc.get("record_id") or "").strip()
            run_id = str(doc.get("run_id") or "").strip()
            body = ""
            if rid and run_id and src:
                path = resolve_run_csv(
                    campaign_id=str(inv.get("campaign_id") or "sabesp_expansao_2026"),
                    run_id=run_id,
                    source=src,
                )
                if path.is_file():
                    for row in read_csv(path):
                        if str(row.get("id") or "") == rid:
                            body = str(row.get("noticia") or "")
                            break
            rows.append(
                {
                    "record_id": rid,
                    "source": src,
                    "run_id": run_id,
                    "url": doc.get("url"),
                    "fonte": src,
                    "noticia": body,
                }
            )
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inventory-json", type=Path, required=True)
    parser.add_argument("--md-out", type=Path, default=None)
    parser.add_argument("--json-out", type=Path, default=None)
    parser.add_argument("--wave", default="B38")
    args = parser.parse_args()
    inv = json.loads(args.inventory_json.read_text(encoding="utf-8"))
    candidates = _candidate_rows_from_inventory(inv)
    if not candidates:
        candidates = inv.get("candidates") or inv.get("candidate_records") or []

    by_hash: dict[str, list[dict]] = defaultdict(list)
    examined = 0
    for row in candidates:
        examined += 1
        body = str(row.get("noticia") or row.get("text") or "")
        sha = text_sha256_from_body(body) if body.strip() else ""
        if not sha:
            continue
        by_hash[sha].append(row)

    groups = []
    excess = 0
    for sha, rows in sorted(by_hash.items(), key=lambda x: -len(x[1])):
        if len(rows) < 2:
            continue
        excess += len(rows) - 1
        groups.append(
            {
                "sha256": sha,
                "count": len(rows),
                "excess": len(rows) - 1,
                "record_ids": [r.get("record_id") or r.get("id") for r in rows],
                "sources": sorted({str(r.get("fonte") or r.get("source") or "") for r in rows}),
                "urls": [r.get("url") for r in rows[:5]],
            }
        )

    stamp = datetime.now(ZoneInfo("America/Sao_Paulo")).strftime("%Y%m%d")
    wave_slug = str(args.wave).lower().replace(".", "")
    md_out = args.md_out or (
        PROJECT_ROOT / f"docs/research_trail/candidate_duplicate_audit_{wave_slug}_{stamp}.md"
    )
    json_out = args.json_out or (
        PROJECT_ROOT / f"docs/research_trail/candidate_duplicate_groups_{wave_slug}_{stamp}.json"
    )
    lines = [
        f"# Auditoria de duplicatas candidatas ({args.wave})",
        "",
        f"Inventário: `{args.inventory_json.name}`",
        f"Candidatos `eligible_proven` examinados: **{examined}**",
        f"Com hash de corpo: **{sum(len(v) for v in by_hash.values())}**",
        f"Grupos com hash repetido: **{len(groups)}**",
        f"Ocorrências excedentes: **{excess}**",
        "",
        "| sha256 (12) | n | excedente | fontes |",
        "|---|---:|---:|---|",
    ]
    for g in groups[:80]:
        lines.append(
            f"| `{g['sha256'][:12]}` | {g['count']} | {g['excess']} | {', '.join(g['sources'])} |"
        )
    full_groups = []
    for sha, rows in sorted(by_hash.items(), key=lambda x: -len(x[1])):
        if len(rows) < 2:
            continue
        full_groups.append(
            {
                "sha256": sha,
                "count": len(rows),
                "excess": len(rows) - 1,
                "records": rows,
            }
        )

    payload = {
        "schema_version": "candidate_duplicate_groups_v1",
        "wave": args.wave,
        "generated_at": datetime.now(ZoneInfo("America/Sao_Paulo")).isoformat(),
        "inventory_source": args.inventory_json.relative_to(PROJECT_ROOT).as_posix(),
        "examined_eligible_proven": examined,
        "groups": full_groups,
        "group_count": len(full_groups),
        "excess_occurrences": excess,
    }
    for path in (md_out, json_out):
        if path.exists() and path.stat().st_size > 0:
            raise SystemExit(f"refusing to overwrite: {path}")
    md_out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    json_out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "examined": examined,
                "groups": len(groups),
                "excess": excess,
                "md_out": str(md_out),
                "json_out": str(json_out),
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())