"""Auditoria editorial dos 152 registros Exame (pilotos 6m)."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
from pathlib import Path
from urllib.parse import urlparse

from modules.scrapers import PROJECT_ROOT
from modules.scrapers.schema.csv import normalize_url


def _read_csv(path: Path) -> tuple[list[dict[str, str]], str | None]:
    if not path.is_file():
        return [], f"missing:{path}"
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle)), None


def _classify_row(row: dict[str, str]) -> dict:
    url = (row.get("url") or "").strip()
    title = (row.get("titulo") or row.get("title") or "").strip()
    body = (row.get("noticia") or row.get("body") or "").strip()
    body_len = len(body)
    title_len = len(title)
    text_hash = hashlib.sha256(body.encode("utf-8")).hexdigest() if body else ""
    canonical = normalize_url(url) if url else ""
    sabesp = bool(re.search(r"sabesp|sbsp3", f"{title} {body}".lower()))
    title_only = body_len < 80 and title_len > 0
    truncated_hint = body.endswith("…") or body.endswith("...")
    dup_title_body = title and body and title == body[: len(title)]
    status = "pending_review"
    if not url:
        status = "identity_uncertain"
    elif body_len < 40:
        status = "partial_or_shell"
    elif not sabesp:
        status = "pertinence_weak"
    elif title_only:
        status = "title_only_risk"
    else:
        status = "auto_pass_heuristic"
    return {
        "id": row.get("id", ""),
        "url": url,
        "canonical_url": canonical,
        "run_hint": row.get("_run_id", ""),
        "data": (row.get("data") or "")[:10],
        "title_len": title_len,
        "body_len": body_len,
        "text_sha256": text_hash,
        "sabesp_mention": sabesp,
        "title_only_risk": title_only,
        "truncated_hint": truncated_hint,
        "title_equals_body_prefix": dup_title_body,
        "editorial_status": status,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--pilot-json",
        default="docs/research_trail/expansion_pilot_6m.json",
        type=Path,
    )
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    meta = json.loads((PROJECT_ROOT / args.pilot_json).read_text(encoding="utf-8"))
    records: list[dict] = []
    missing: list[str] = []
    seen_canonical: dict[str, str] = {}
    runs_map = meta.get("runs") or {}
    for run_id, run_meta in runs_map.items():
        if not isinstance(run_meta, dict):
            continue
        csv_path = PROJECT_ROOT / f"data/campaigns/sabesp_expansao_2026/scrapers/runs/{run_id}/raw/exame.csv"
        rows, miss = _read_csv(csv_path)
        if miss:
            missing.append(f"{run_id}:{miss}")
            continue
        for row in rows:
            tagged = dict(row)
            tagged["_run_id"] = run_id
            item = _classify_row(tagged)
            item["source_run"] = run_id
            canon = item["canonical_url"]
            if canon and canon in seen_canonical:
                item["duplicate_of"] = seen_canonical[canon]
                item["editorial_status"] = "duplicate_url"
            elif canon:
                seen_canonical[canon] = item["id"] or canon
            records.append(item)
    by_status: dict[str, int] = {}
    for row in records:
        st = str(row.get("editorial_status", "unknown"))
        by_status[st] = by_status.get(st, 0) + 1
    payload = {
        "schema_version": "exame_editorial_audit_v1",
        "generated_from": str(args.pilot_json),
        "records": records,
        "counts": {
            "records": len(records),
            "unique_canonical_urls": len(seen_canonical),
            "by_editorial_status": by_status,
        },
        "missing_inputs": missing,
        "note": "auto_pass_heuristic ≠ aprovação editorial humana",
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(payload["counts"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())