"""Ledger por documento candidato — hashes reproduzíveis a partir de CSV/sidecar."""

from __future__ import annotations

from typing import Any, Mapping

from modules.datasets.annotation_eligibility import frozen_text_sha256
from modules.datasets.scientific_inventory_selection import select_canonical_inventory_rows
from modules.scrapers.benchmark.cvm_sidecar_evidence import text_sha256_from_body


def build_eligible_inventory_index(inv: dict[str, Any]) -> dict[str, dict[str, Any]]:
    eligible_rows: list[dict[str, Any]] = []
    for job in inv.get("jobs") or []:
        src = str(job.get("source") or "")
        for doc in (job.get("dedupe_merge") or {}).get("reconciled_documents") or []:
            if str(doc.get("terminal_disposition") or "") != "eligible_proven":
                continue
            row = dict(doc)
            row["source"] = src
            eligible_rows.append(row)
    return select_canonical_inventory_rows(eligible_rows)


def ledger_verification_status(
    *,
    computed_body_sha256: str,
    computed_frozen_sha256: str,
    inventory_body_sha256: str | None,
    inventory_frozen_sha256: str | None,
    materialized: bool,
) -> str:
    if not materialized or not computed_body_sha256:
        return "materialization_failed"
    inv_body = (inventory_body_sha256 or "").strip()
    inv_frozen = (inventory_frozen_sha256 or "").strip()
    if not inv_body and not inv_frozen:
        return "first_time_hash"
    if inv_body and computed_body_sha256 != inv_body:
        return "body_hash_mismatch"
    if inv_frozen and computed_frozen_sha256 != inv_frozen:
        return "frozen_text_hash_mismatch"
    if inv_body or inv_frozen:
        return "verified_against_inventory"
    return "first_time_hash"


def build_ledger_row(
    *,
    record_id: str,
    inv_row: Mapping[str, Any],
    candidate: Any | None,
) -> dict[str, Any]:
    inv_body = str(inv_row.get("body_sha256") or inv_row.get("text_sha256") or "").strip() or None
    inv_frozen = str(inv_row.get("frozen_text_sha256") or "").strip() or None
    if candidate is None:
        status = "materialization_failed"
        computed_body = ""
        computed_frozen = ""
    else:
        computed_body = str(candidate.body_sha256 or "")
        computed_frozen = frozen_text_sha256(candidate.titulo, candidate.noticia)
        status = ledger_verification_status(
            computed_body_sha256=computed_body,
            computed_frozen_sha256=computed_frozen,
            inventory_body_sha256=inv_body,
            inventory_frozen_sha256=inv_frozen,
            materialized=bool(computed_body),
        )
    return {
        "record_id": record_id,
        "source": str(inv_row.get("source") or getattr(candidate, "source", "") or ""),
        "campaign_id": str(inv_row.get("campaign_id") or ""),
        "collection_round": str(inv_row.get("collection_round") or ""),
        "run_id": str(inv_row.get("run_id") or getattr(candidate, "run_id", "") or ""),
        "canonical_url": str(inv_row.get("url") or getattr(candidate, "url", "") or "") or None,
        "inventory_body_sha256": inv_body,
        "inventory_frozen_text_sha256": inv_frozen,
        "computed_body_sha256": computed_body or None,
        "computed_frozen_text_sha256": computed_frozen or None,
        "hash_verification_status": status,
        "publication_date_inventory": (
            str(inv_row.get("data") or inv_row.get("publication_date") or "")[:10] or None
        ),
        "publication_day_view": getattr(candidate, "publication_day_view", None),
        "temporal_resolution_status": (
            (candidate.publication_provenance or {}).get("temporal_resolution_status")
            if candidate and getattr(candidate, "publication_provenance", None)
            else None
        ),
    }


def build_scientific_candidate_ledger(
    inv: dict[str, Any],
    *,
    candidates: list[Any],
) -> dict[str, Any]:
    canonical = build_eligible_inventory_index(inv)
    by_id = {d.record_id: d for d in candidates}
    rows: list[dict[str, Any]] = []
    stats: dict[str, int] = {}
    for rid in sorted(canonical):
        row = build_ledger_row(record_id=rid, inv_row=canonical[rid], candidate=by_id.get(rid))
        stats[row["hash_verification_status"]] = stats.get(row["hash_verification_status"], 0) + 1
        rows.append(row)
    verified = stats.get("verified_against_inventory", 0) + stats.get("first_time_hash", 0)
    failures = [
        r
        for r in rows
        if r["hash_verification_status"]
        in {
            "materialization_failed",
            "body_hash_mismatch",
            "frozen_text_hash_mismatch",
        }
    ]
    return {
        "schema_version": "scientific_candidate_ledger_v1",
        "wave": "B42",
        "row_count": len(rows),
        "expected_row_count": 5772,
        "hash_verification_counts": stats,
        "verified_or_first_time_count": verified,
        "historical_hash_unavailable_count": stats.get("first_time_hash", 0),
        "fail_closed": len(failures) == 0 and len(rows) == 5772,
        "failures_sample": failures[:50],
        "rows": rows,
    }


def snapshot_validation_from_ledger(ledger_payload: dict[str, Any]) -> list[dict[str, Any]]:
    failures: list[dict[str, Any]] = []
    for row in ledger_payload.get("rows") or []:
        status = str(row.get("hash_verification_status") or "")
        if status == "materialization_failed":
            failures.append({"record_id": row.get("record_id"), "reason": status})
        elif status == "body_hash_mismatch":
            failures.append(
                {
                    "record_id": row.get("record_id"),
                    "reason": status,
                    "inventory": row.get("inventory_body_sha256"),
                    "loaded": row.get("computed_body_sha256"),
                }
            )
        elif status == "frozen_text_hash_mismatch":
            failures.append(
                {
                    "record_id": row.get("record_id"),
                    "reason": status,
                    "inventory": row.get("inventory_frozen_text_sha256"),
                    "loaded": row.get("computed_frozen_text_sha256"),
                }
            )
    return failures


def body_sha256_from_csv_row(row: Mapping[str, str]) -> str:
    body = str(row.get("noticia") or "")
    return text_sha256_from_body(body) if body.strip() else ""