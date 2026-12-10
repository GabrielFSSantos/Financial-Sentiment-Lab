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
            path: Path | None = None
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
                    "stable_id": doc.get("stable_id"),
                    "source": src,
                    "run_id": run_id,
                    "url": doc.get("url"),
                    "fonte": src,
                    "noticia": body,
                    "titulo": doc.get("titulo") or doc.get("title"),
                    "data": doc.get("data") or doc.get("publication_date"),
                    "integrity_status": doc.get("integrity_status"),
                    "document_version": doc.get("document_version") or doc.get("version"),
                }
            )
            if not rows[-1]["titulo"] or not rows[-1]["data"]:
                if path is not None and path.is_file():
                    for row in read_csv(path):
                        if str(row.get("id") or "") == rid:
                            if not rows[-1]["titulo"]:
                                rows[-1]["titulo"] = row.get("titulo") or row.get("title")
                            if not rows[-1]["data"]:
                                rows[-1]["data"] = (row.get("data") or "")[:10] or None
                            break
    return rows


_FORBIDDEN_SERIALIZED_KEYS = frozenset(
    {"noticia", "text", "body", "documental_text", "content", "html"}
)


def _metadata_record(row: dict) -> dict:
    body = str(row.get("noticia") or row.get("text") or "")
    body_sha = text_sha256_from_body(body) if body.strip() else ""
    pub = str(row.get("data") or row.get("publication_date") or "").strip() or None
    if pub and len(pub) >= 10:
        pub = pub[:10]
    return {
        "record_id": row.get("record_id") or row.get("id"),
        "stable_id": row.get("stable_id"),
        "source": row.get("source") or row.get("fonte"),
        "canonical_url": row.get("url"),
        "publication_date": pub,
        "publication_timestamp": row.get("publication_timestamp"),
        "publication_date_source": "inventory_or_csv_data" if pub else None,
        "title": row.get("titulo") or row.get("title"),
        "run_id": row.get("run_id"),
        "document_version": row.get("document_version"),
        "integrity_status": row.get("integrity_status"),
        "body_sha256": body_sha or None,
        "body_length": len(body) if body else 0,
    }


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
    resolved = 0
    for row in candidates:
        examined += 1
        body = str(row.get("noticia") or row.get("text") or "")
        sha = text_sha256_from_body(body) if body.strip() else ""
        if not sha:
            continue
        resolved += 1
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
        meta_rows = [_metadata_record(r) for r in rows]
        sources = sorted({str(m.get("source") or "") for m in meta_rows if m.get("source")})
        full_groups.append(
            {
                "text_sha256": sha,
                "group_size": len(rows),
                "excess_count": len(rows) - 1,
                "source_combination": "+".join(sources),
                "records": meta_rows,
            }
        )

    payload = {
        "schema_version": "candidate_duplicate_groups_v2",
        "hashing_method": "sha256_utf8_body_text_sha256_from_body",
        "wave": args.wave,
        "generated_at": datetime.now(ZoneInfo("America/Sao_Paulo")).isoformat(),
        "inventory_source": args.inventory_json.relative_to(PROJECT_ROOT).as_posix(),
        "candidate_count": examined,
        "resolved_candidate_count": resolved,
        "missing_candidate_count": examined - resolved,
        "distinct_hash_count": len(by_hash),
        "group_count": len(full_groups),
        "excess_occurrences": excess,
        "groups": full_groups,
    }
    serialized = json.dumps(payload, ensure_ascii=False)
    for forbidden in _FORBIDDEN_SERIALIZED_KEYS:
        if f'"{forbidden}"' in serialized:
            raise SystemExit(f"refusing to serialize forbidden key in payload: {forbidden}")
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