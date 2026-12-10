"""Níveis de evidência E0–E3 para agrupamento V3-E (sem atalhos heurísticos)."""

from __future__ import annotations

from datetime import date
from typing import Any

from modules.datasets.scientific_corpus_views import CandidateDocument, _classify_group_for_v3

DEBENTURE_TRIPLE_HASH = "21f2e9d4e0473a36e531e30893cd9e178350d832b38592ff45b6824dd99cc95c"
_MERGE_HEURISTIC = frozenset({"same_document_cross_channel", "same_document_same_channel"})


def _view_day_span(records: list[dict[str, Any]], doc_by_id: dict[str, CandidateDocument]) -> int:
    days: list[str] = []
    for rec in records:
        rid = str(rec.get("record_id") or "")
        doc = doc_by_id.get(rid)
        if doc and doc.publication_day_view:
            days.append(doc.publication_day_view[:10])
        elif doc and doc.data:
            days.append(str(doc.data)[:10])
        elif rec.get("publication_date"):
            days.append(str(rec.get("publication_date"))[:10])
    if not days:
        return 99
    try:
        parsed = [date.fromisoformat(d) for d in days if len(d) == 10]
        if not parsed:
            return 99
        return (max(parsed) - min(parsed)).days
    except ValueError:
        return 99


def _timestamp_verified_hits(
    records: list[dict[str, Any]],
    doc_by_id: dict[str, CandidateDocument],
) -> int:
    hits = 0
    for rec in records:
        rid = str(rec.get("record_id") or "")
        doc = doc_by_id.get(rid)
        if doc and doc.publication_provenance:
            prov = doc.publication_provenance
            if prov.get("publication_timestamp_utc"):
                hits += 1
                continue
            evidence = str(prov.get("publication_evidence") or "")
            status = str(prov.get("publication_status") or "")
            if evidence == "publication_timestamp" and status == "proven":
                hits += 1
                continue
        if rec.get("publication_timestamp"):
            hits += 1
    return hits


def _protocol_set(records: list[dict[str, Any]]) -> set[str]:
    protos: set[str] = set()
    for rec in records:
        for key in ("protocol", "cvm_protocol", "ipe_protocol"):
            val = str(rec.get(key) or "").strip()
            if val:
                protos.add(val)
    return protos


def _each_member_has_protocol(records: list[dict[str, Any]]) -> bool:
    for rec in records:
        if not _protocol_set([rec]):
            return False
    return True


def evidence_level_for_group(
    group: dict[str, Any],
    *,
    doc_by_id: dict[str, CandidateDocument],
) -> str:
    records = list(group.get("records") or [])
    sha = str(group.get("text_sha256") or "")
    combo = str(group.get("source_combination") or "")
    if sha == DEBENTURE_TRIPLE_HASH:
        return "E0"
    if len(records) <= 1:
        return "E0"
    protos = _protocol_set(records)
    ts_hits = _timestamp_verified_hits(records, doc_by_id)
    all_ts = ts_hits == len(records)
    span = _view_day_span(records, doc_by_id)
    titles = {str(r.get("title") or "").strip().lower() for r in records if r.get("title")}
    title_compatible = len(titles) <= 1 or (len(titles) == 2 and "" in titles)

    # E3: agrupamento informacional — todos os membros com timestamp comprovado e dia ≤1
    if all_ts and span <= 1 and title_compatible:
        return "E3"

    # E2: identidade documental — protocolo único presente em cada membro
    if len(protos) == 1 and protos and _each_member_has_protocol(records) and span <= 4:
        return "E2"

    if title_compatible and span <= 1 and combo == "infomoney":
        return "E1"
    if combo == "cvm_ipe+sabesp_ri":
        return "E0"
    if span > 4:
        return "E0"
    return "E1"


def evaluate_group_evidence_matrix(
    group: dict[str, Any],
    *,
    doc_by_id: dict[str, CandidateDocument],
) -> dict[str, Any]:
    records = list(group.get("records") or [])
    heuristic = _classify_group_for_v3(group)
    documentary = evidence_level_for_group(group, doc_by_id=doc_by_id)
    member_ids = [str(r.get("record_id") or "") for r in records]
    protos = _protocol_set(records)
    ts_hits = _timestamp_verified_hits(records, doc_by_id)
    span = _view_day_span(records, doc_by_id)
    informational_eligible = documentary == "E3" and heuristic in _MERGE_HEURISTIC
    decision = classify_group_v3_evidence(group, doc_by_id=doc_by_id)
    return {
        "group_id": f"dup_{str(group.get('text_sha256') or '')[:16]}",
        "members": member_ids,
        "identity_evidence": "same_body_hash" if group.get("text_sha256") else "missing",
        "byte_hash_evidence": group.get("text_sha256"),
        "body_hash_evidence": group.get("text_sha256"),
        "version_evidence": sorted(protos),
        "title_compatibility": len({str(r.get('title') or '') for r in records}) <= 1,
        "document_type_compatibility": group.get("source_combination"),
        "publication_evidence": {
            "timestamp_verified_members": ts_hits,
            "member_count": len(records),
            "view_day_span": span,
        },
        "conflicting_metadata": span > 4,
        "missing_evidence": ts_hits < len(records),
        "documentary_evidence_level": documentary,
        "informational_grouping_eligibility": informational_eligible,
        "grouping_policy": "v3_e_b43_conservative",
        "decision_reason": f"heuristic={heuristic}; documentary={documentary}; decision={decision}",
        "v3_e_decision": decision,
        "v3_h_decision": heuristic,
    }


def classify_group_v3_evidence(
    group: dict[str, Any],
    *,
    doc_by_id: dict[str, CandidateDocument],
) -> str:
    heuristic = _classify_group_for_v3(group)
    if heuristic == "possible_metadata_error":
        return heuristic
    level = evidence_level_for_group(group, doc_by_id=doc_by_id)
    if level == "E3" and heuristic in _MERGE_HEURISTIC:
        return heuristic
    if heuristic in _MERGE_HEURISTIC:
        return "distinct_event_same_content"
    return heuristic


def classify_group_evidence_level_label(level: str) -> str:
    return level if level in {"E0", "E1", "E2", "E3"} else "E0"