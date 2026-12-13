#!/usr/bin/env python3
"""Consolida classificação + recuperação de piloto institucional (sem reclassificar URLs)."""

from __future__ import annotations

import argparse
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from modules.scrapers import PROJECT_ROOT
from modules.scrapers.recollection.institutional_pilot_urls import classify_institutional_pilot_url

_ATTEMPT_DETAIL_RE = re.compile(r"detail='([^']*)'")


def _load_entries(path: Path) -> list[dict[str, Any]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    return list(payload.get("entries") or [])


def _by_url(entries: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for row in entries:
        url = str(row.get("url") or "").strip()
        if url:
            out[url] = row
    return out


def _deepen_recovery(row: dict[str, Any], *, since: str, until: str) -> dict[str, Any]:
    url = str(row.get("url") or "")
    classification = dict(row.get("classification") or {})
    recovery = dict(row.get("recovery") or {})
    outcome = str(recovery.get("outcome_kind") or "")
    attempts = recovery.get("attempts") or []
    attempt_details = []
    for item in attempts:
        text = str(item)
        m = _ATTEMPT_DETAIL_RE.search(text)
        attempt_details.append(m.group(1) if m else text[:200])
    refreshed = classify_institutional_pilot_url(
        url=url,
        since=since,
        until=until,
        published=str(row.get("legacy_published_field") or ""),
    )
    reject_ok = None
    if outcome == "reject":
        reject_ok = bool(
            refreshed.get("disposition") in {"undated_not_in_window", "dated_out_of_window"}
            and outcome in {"reject", "operational", "date_unresolved"}
        )
    return {
        "url": url,
        "classification": classification,
        "classification_refresh": refreshed,
        "recovery": recovery,
        "recovery_deepened": {
            "outcome_kind": outcome,
            "attempt_details": attempt_details,
            "reject_validation_ok": reject_ok,
            "temporal_evidence_chain": {
                "classification_evidence": (classification.get("temporal") or {}).get("evidence"),
                "refresh_evidence": (refreshed.get("temporal") or {}).get("evidence"),
                "attempt_primary_detail": attempt_details[0] if attempt_details else None,
            },
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--classification-json", type=Path, required=True)
    parser.add_argument("--recovery-json", type=Path, required=True)
    parser.add_argument("--json-out", type=Path, required=True)
    args = parser.parse_args()

    class_payload = json.loads(args.classification_json.read_text(encoding="utf-8"))
    recv_payload = json.loads(args.recovery_json.read_text(encoding="utf-8"))
    since = str(recv_payload.get("since") or class_payload.get("since") or "")[:10]
    until = str(recv_payload.get("until") or class_payload.get("until") or "")[:10]
    site = str(recv_payload.get("site") or class_payload.get("site") or "")

    by_class = _by_url(_load_entries(args.classification_json))
    by_recv = _by_url(_load_entries(args.recovery_json))
    urls = sorted(set(by_class) | set(by_recv))
    consolidated = [_deepen_recovery(by_recv.get(u) or by_class[u], since=since, until=until) for u in urls]

    def _count_outcome(kind: str) -> int:
        return sum(
            1
            for e in consolidated
            if (e.get("recovery_deepened") or {}).get("outcome_kind") == kind
        )

    rejects_validated = sum(
        1
        for e in consolidated
        if (e.get("recovery_deepened") or {}).get("reject_validation_ok") is True
    )

    payload = {
        "schema_version": "institutional_pilot_consolidated_evidence_v1",
        "generated_at": datetime.now(ZoneInfo("America/Sao_Paulo")).isoformat(),
        "site": site,
        "since": since,
        "until": until,
        "source_classification": args.classification_json.relative_to(PROJECT_ROOT).as_posix()
        if args.classification_json.is_relative_to(PROJECT_ROOT)
        else str(args.classification_json),
        "source_recovery": args.recovery_json.relative_to(PROJECT_ROOT).as_posix()
        if args.recovery_json.is_relative_to(PROJECT_ROOT)
        else str(args.recovery_json),
        "legacy_in_window_count": int(recv_payload.get("legacy_in_window_count") or 0),
        "strict_in_window_count": int(recv_payload.get("strict_in_window_count") or 0),
        "summary": {
            "entries": len(consolidated),
            "recovery_date_unresolved": _count_outcome("date_unresolved"),
            "recovery_operational": _count_outcome("operational"),
            "recovery_reject": _count_outcome("reject"),
            "reject_validation_ok": rejects_validated,
            "listing_page_not_document": sum(
                1
                for e in consolidated
                if (e.get("classification") or {}).get("disposition") == "listing_page_not_document"
            ),
        },
        "entries": consolidated,
    }
    args.json_out.parent.mkdir(parents=True, exist_ok=True)
    if args.json_out.exists() and args.json_out.stat().st_size > 0:
        raise SystemExit(f"refusing to overwrite: {args.json_out}")
    args.json_out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"out": str(args.json_out), "summary": payload["summary"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())