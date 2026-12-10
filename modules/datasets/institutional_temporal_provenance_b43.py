"""Proveniência temporal por membro — grupos CVM×RI (B.43)."""

from __future__ import annotations

from typing import Any

from modules.datasets.institutional_publication_provenance import (
    publication_day_for_views,
    resolve_institutional_publication_provenance,
)
from modules.datasets.scientific_corpus_views import CandidateDocument


def build_institutional_temporal_provenance(
    dup_groups: list[dict[str, Any]],
    *,
    doc_by_id: dict[str, CandidateDocument],
) -> dict[str, Any]:
    cross = [g for g in dup_groups if str(g.get("source_combination") or "") == "cvm_ipe+sabesp_ri"]
    member_rows: list[dict[str, Any]] = []
    group_summaries: list[dict[str, Any]] = []
    for g in cross:
        records = list(g.get("records") or [])
        members_detail = []
        norm_days: list[str] = []
        for rec in records:
            rid = str(rec.get("record_id") or "")
            doc = doc_by_id.get(rid)
            src = str(rec.get("source") or "")
            inv_date = str(rec.get("publication_date") or "")[:10] or None
            meta: dict[str, Any] = {"csv_data": inv_date or ""}
            if doc and doc.publication_provenance:
                meta.update({k: v for k, v in doc.publication_provenance.items() if v is not None})
            prov = resolve_institutional_publication_provenance(source=src, meta=meta)
            utc_day = publication_day_for_views(prov, policy="utc_civil_from_timestamp_else_inventory_date")
            local_day = publication_day_for_views(prov, policy="local_civil")
            if utc_day:
                norm_days.append(utc_day[:10])
            detail = {
                "record_id": rid,
                "source": src,
                "inventory_date": inv_date,
                "original_field_semantics": prov.get("publication_evidence"),
                "resolution_status": prov.get("publication_status"),
                "publication_timestamp_utc": prov.get("publication_timestamp_utc"),
                "day_utc": utc_day[:10] if utc_day else None,
                "day_local": local_day[:10] if local_day else None,
                "fallback_used": prov.get("fallback_chain"),
                "provisional_date": prov.get("provisional_publication_date"),
            }
            members_detail.append(detail)
            member_rows.append(detail)
        inv_dates = [d["inventory_date"] for d in members_detail if d.get("inventory_date")]
        inv_span = 0
        if len(inv_dates) >= 2:
            try:
                from datetime import date

                parsed = [date.fromisoformat(d) for d in inv_dates if d and len(d) == 10]
                if parsed:
                    inv_span = (max(parsed) - min(parsed)).days
            except ValueError:
                pass
        norm_span = 0
        if len(norm_days) >= 2:
            try:
                from datetime import date

                parsed = [date.fromisoformat(d) for d in norm_days]
                if parsed:
                    norm_span = (max(parsed) - min(parsed)).days
            except ValueError:
                pass
        cause = "insufficient_information"
        if norm_span == 0 and inv_span == 0:
            cause = "coincidence_after_normalization_not_proven_cause"
        elif inv_span == 1 and norm_span == 0:
            cause = "timezone_hypothesis_requires_per_member_proof"
        elif norm_span > 4:
            cause = "distinct_publication_semantics_likely"
        group_summaries.append(
            {
                "text_sha256_prefix": str(g.get("text_sha256") or "")[:16],
                "member_count": len(members_detail),
                "inventory_date_span_days": inv_span,
                "normalized_utc_span_days": norm_span,
                "likely_cause_category": cause,
                "members": members_detail,
            }
        )
    return {
        "schema_version": "institutional_temporal_provenance_v2",
        "wave": "B43",
        "cvm_ri_group_count": len(cross),
        "member_evidence_rows": len(member_rows),
        "groups": group_summaries,
    }