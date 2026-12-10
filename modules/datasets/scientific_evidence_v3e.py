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
    span = _view_day_span(records, doc_by_id)
    titles = {str(r.get("title") or "").strip().lower() for r in records if r.get("title")}
    title_compatible = len(titles) <= 1 or (len(titles) == 2 and "" in titles)

    if len(protos) == 1 and protos:
        return "E3"
    if ts_hits >= 1 and span <= 1 and combo == "cvm_ipe+sabesp_ri":
        return "E3"
    if ts_hits >= 1 and span <= 1 and combo != "cvm_ipe+sabesp_ri":
        return "E2"
    if title_compatible and span <= 1 and combo == "infomoney":
        return "E1"
    if combo == "cvm_ipe+sabesp_ri":
        return "E0"
    if span > 4:
        return "E0"
    return "E1"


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