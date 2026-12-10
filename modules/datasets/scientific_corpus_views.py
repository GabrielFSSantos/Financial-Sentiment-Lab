"""Visões científicas candidatas V0–V4 (não destrutivas, determinísticas)."""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Iterable

import pandas as pd

from modules.datasets.annotation_eligibility import frozen_text_sha256
from modules.datasets.institutional_publication_provenance import (
    publication_day_for_views,
    resolve_institutional_publication_provenance,
)
from modules.datasets.p8_ri_evidence import link_ri_csv_row, load_ri_sidecar_index
from modules.datasets.scientific_inventory_selection import select_canonical_inventory_rows
from modules.research.io.week_key import week_key_from_timestamp
from modules.scrapers.benchmark.cvm_sidecar_evidence import (
    link_csv_row_to_sidecar,
    load_cvm_sidecar_index,
)
from modules.scrapers import PROJECT_ROOT
from modules.scrapers.benchmark.cvm_sidecar_evidence import text_sha256_from_body
from modules.scrapers.campaign.csv_run_audit import resolve_run_csv
from modules.scrapers.schema.csv import read_csv

POLICY_VERSION = "scientific_corpus_views_b41_v1"
VIEW_TEMPORAL_POLICY = "utc_civil_from_timestamp_else_inventory_date"
_VIEW_DAY_POLICY = "utc_civil_from_timestamp_else_inventory_date"
_CSV_ROW_CACHE: dict[tuple[str, str, str], list[dict[str, str]]] = {}


@dataclass
class CandidateDocument:
    record_id: str
    source: str
    run_id: str
    url: str | None
    titulo: str
    data: str | None
    body_sha256: str
    body_length: int
    terminal_disposition: str = "eligible_proven"
    document_version: str | None = None
    integrity_status: str | None = None
    noticia: str = ""
    publication_day_view: str | None = None

    def as_manifest_row(self) -> dict[str, Any]:
        return {
            "record_id": self.record_id,
            "source": self.source,
            "run_id": self.run_id,
            "url": self.url,
            "title": self.titulo,
            "publication_date": self.data,
            "publication_day_view": self.publication_day_view,
            "body_sha256": self.body_sha256,
            "body_length": self.body_length,
            "frozen_text_sha256": frozen_text_sha256(self.titulo, self.noticia),
        }


def _cached_run_rows(*, campaign_id: str, run_id: str, source: str) -> list[dict[str, str]]:
    key = (campaign_id, run_id, source)
    if key not in _CSV_ROW_CACHE:
        path = resolve_run_csv(campaign_id=campaign_id, run_id=run_id, source=source)
        _CSV_ROW_CACHE[key] = list(read_csv(path)) if path.is_file() else []
    return _CSV_ROW_CACHE[key]


def _lookup_csv_row(
    *,
    campaign_id: str,
    run_id: str,
    source: str,
    record_id: str,
) -> dict[str, str] | None:
    for row in _cached_run_rows(campaign_id=campaign_id, run_id=run_id, source=source):
        if str(row.get("id") or "") == record_id:
            return row
    return None


def _resolve_view_publication_day(
    *,
    source: str,
    record_id: str,
    run_id: str,
    csv_row: dict[str, str] | None,
    body_sha256: str,
    cvm_index: dict[str, list[dict[str, Any]]] | None,
    ri_index: dict[str, dict[str, Any]] | None,
) -> str | None:
    meta: dict[str, Any] = {}
    if csv_row:
        meta["csv_data"] = str(csv_row.get("data") or "")[:10]
    if source == "cvm_ipe" and cvm_index is not None:
        sidecar, _link = link_csv_row_to_sidecar(
            record_id=record_id,
            run_id=run_id,
            sidecar_index=cvm_index,
            body_text_sha256=body_sha256,
        )
        if sidecar:
            meta.update(sidecar)
    elif source == "sabesp_ri" and ri_index is not None:
        sidecar, _link = link_ri_csv_row(
            record_id=record_id,
            run_id=run_id,
            sidecar_index=ri_index,
            body_text_sha256=body_sha256,
        )
        if sidecar:
            meta.update(sidecar)
    prov = resolve_institutional_publication_provenance(source=source, meta=meta)
    return publication_day_for_views(prov, policy=_VIEW_DAY_POLICY)


def load_candidate_documents_from_inventory(
    inv: dict[str, Any],
    *,
    cvm_index: dict[str, list[dict[str, Any]]] | None = None,
    ri_index: dict[str, dict[str, Any]] | None = None,
) -> list[CandidateDocument]:
    campaign_id = str(inv.get("campaign_id") or "sabesp_expansao_2026")
    eligible_rows: list[dict[str, Any]] = []
    for job in inv.get("jobs") or []:
        src = str(job.get("source") or "")
        for doc in (job.get("dedupe_merge") or {}).get("reconciled_documents") or []:
            if str(doc.get("terminal_disposition") or "") != "eligible_proven":
                continue
            row = dict(doc)
            row["source"] = src
            eligible_rows.append(row)
    canonical = select_canonical_inventory_rows(eligible_rows)
    docs: list[CandidateDocument] = []
    for rid in sorted(canonical):
        doc = canonical[rid]
        src = str(doc.get("source") or "")
        run_id = str(doc.get("run_id") or "").strip()
        body = ""
        titulo = str(doc.get("titulo") or doc.get("title") or "")
        pub = str(doc.get("data") or doc.get("publication_date") or "").strip() or None
        if pub and len(pub) >= 10:
            pub = pub[:10]
        csv_row = None
        if rid and run_id and src:
            csv_row = _lookup_csv_row(
                campaign_id=campaign_id,
                run_id=run_id,
                source=src,
                record_id=rid,
            )
            if csv_row:
                body = str(csv_row.get("noticia") or "")
                if not titulo:
                    titulo = str(csv_row.get("titulo") or csv_row.get("title") or "")
                if not pub:
                    raw = str(csv_row.get("data") or "").strip()
                    pub = raw[:10] if len(raw) >= 10 else None
        sha = text_sha256_from_body(body) if body.strip() else ""
        if not sha:
            continue
        view_day = _resolve_view_publication_day(
            source=src,
            record_id=rid,
            run_id=run_id,
            csv_row=csv_row,
            body_sha256=sha,
            cvm_index=cvm_index,
            ri_index=ri_index,
        )
        docs.append(
            CandidateDocument(
                record_id=rid,
                source=src,
                run_id=run_id,
                url=str(doc.get("url") or "") or None,
                titulo=titulo,
                data=pub,
                body_sha256=sha,
                body_length=len(body),
                terminal_disposition=str(doc.get("terminal_disposition") or "eligible_proven"),
                document_version=doc.get("document_version") or doc.get("version"),
                integrity_status=doc.get("integrity_status"),
                noticia=body,
                publication_day_view=view_day or pub,
            )
        )
    return docs


def load_sidecar_indices_for_inventory(inv: dict[str, Any]) -> tuple[dict[str, list[Any]], dict[str, dict[str, Any]]]:
    campaign_id = str(inv.get("campaign_id") or "sabesp_expansao_2026")
    run_ids: set[str] = set()
    for job in inv.get("jobs") or []:
        for doc in (job.get("dedupe_merge") or {}).get("reconciled_documents") or []:
            rid = str(doc.get("run_id") or "").strip()
            if rid:
                run_ids.add(rid)
    cvm = load_cvm_sidecar_index(campaign_id=campaign_id, run_ids=run_ids)
    ri = load_ri_sidecar_index(campaign_id=campaign_id, run_ids=run_ids)
    return cvm, ri


def load_pertinence_review_from_inventory(inv: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    campaign_id = str(inv.get("campaign_id") or "sabesp_expansao_2026")
    for job in inv.get("jobs") or []:
        src = str(job.get("source") or "")
        for doc in (job.get("dedupe_merge") or {}).get("reconciled_documents") or []:
            if str(doc.get("terminal_disposition") or "") != "pertinence_review":
                continue
            rid = str(doc.get("record_id") or "").strip()
            run_id = str(doc.get("run_id") or "").strip()
            body = ""
            titulo = str(doc.get("titulo") or doc.get("title") or "")
            pub = str(doc.get("data") or "").strip()[:10] or None
            if rid and run_id and src:
                path = resolve_run_csv(campaign_id=campaign_id, run_id=run_id, source=src)
                if path.is_file():
                    for row in read_csv(path):
                        if str(row.get("id") or "") == rid:
                            body = str(row.get("noticia") or "")
                            titulo = titulo or str(row.get("titulo") or "")
                            break
            sha = text_sha256_from_body(body) if body.strip() else ""
            rows.append(
                {
                    "record_id": rid,
                    "source": src,
                    "run_id": run_id,
                    "publication_date": pub,
                    "title": titulo,
                    "body_sha256": sha or None,
                    "terminal_disposition": "pertinence_review",
                    "human_review_required": True,
                }
            )
    return rows


def _rep_key(doc: CandidateDocument) -> tuple[str, str, str]:
    return (doc.data or "9999-12-31", doc.source or "", doc.record_id or "")


def _count_temporal(units: Iterable[dict[str, Any]]) -> dict[str, int]:
    days: set[str] = set()
    weeks: set[str] = set()
    for u in units:
        d = u.get("representative_publication_day_view") or u.get("representative_publication_date")
        if not d:
            continue
        days.add(str(d)[:10])
        wk = week_key_from_timestamp(d)
        if pd.notna(wk):
            weeks.add(pd.Timestamp(wk).date().isoformat())
    return {"days_with_units": len(days), "weeks_with_units": len(weeks)}


@dataclass
class ViewBuildResult:
    view_id: str
    policy_description: str
    candidate_count: int
    unit_count: int
    units: list[dict[str, Any]]
    membership_map: dict[str, list[str]]
    representative_by_unit: dict[str, str]
    unresolved_cases: list[dict[str, Any]] = field(default_factory=list)
    document_to_unit: dict[str, str] = field(default_factory=dict)
    document_to_representative: dict[str, str] = field(default_factory=dict)

    def manifest_payload(
        self,
        *,
        input_stamp: str,
        input_sha256: str,
        generated_at: str,
    ) -> dict[str, Any]:
        scientific_body = {
            "view_id": self.view_id,
            "view_version": POLICY_VERSION,
            "input_inventory_stamp": input_stamp,
            "input_inventory_sha256": input_sha256,
            "policy_version": POLICY_VERSION,
            "policy_description": self.policy_description,
            "candidate_count": self.candidate_count,
            "unit_count": self.unit_count,
            "temporal_policy": VIEW_TEMPORAL_POLICY,
            "protection_policy": "benchmark_ids_preserved_in_mapping",
            "membership_map": self.membership_map,
            "selected_representatives": self.representative_by_unit,
            "unresolved_cases": self.unresolved_cases,
            "temporal_coverage": _count_temporal(self.units),
        }
        scientific_hash = hashlib.sha256(
            json.dumps(scientific_body, sort_keys=True, ensure_ascii=False).encode()
        ).hexdigest()
        body = {
            **scientific_body,
            "generation_timestamp": generated_at,
            "scientific_content_sha256": scientific_hash,
        }
        body["artifact_sha256"] = hashlib.sha256(
            json.dumps(body, sort_keys=True, ensure_ascii=False).encode()
        ).hexdigest()
        return body


def _unit_record(
    *,
    unit_id: str,
    representative: CandidateDocument,
    member_ids: list[str],
    **extra: Any,
) -> dict[str, Any]:
    return {
        "unit_id": unit_id,
        "representative_id": representative.record_id,
        "representative_source": representative.source,
        "representative_publication_date": representative.data,
        "representative_publication_day_view": representative.publication_day_view,
        "member_ids": member_ids,
        "body_sha256": representative.body_sha256,
        **extra,
    }


def build_view_v0(documents: list[CandidateDocument]) -> ViewBuildResult:
    units = []
    membership: dict[str, list[str]] = {}
    rep_by_unit: dict[str, str] = {}
    doc_unit: dict[str, str] = {}
    doc_rep: dict[str, str] = {}
    for doc in documents:
        uid = f"v0_doc:{doc.record_id}"
        units.append(
            {
                "unit_id": uid,
                "representative_id": doc.record_id,
                "representative_source": doc.source,
                "representative_publication_date": doc.data,
                "member_ids": [doc.record_id],
                "body_sha256": doc.body_sha256,
            }
        )
        membership[uid] = [doc.record_id]
        rep_by_unit[uid] = doc.record_id
        doc_unit[doc.record_id] = uid
        doc_rep[doc.record_id] = doc.record_id
    return ViewBuildResult(
        view_id="V0_document",
        policy_description="Um documento candidato por unidade (sem deduplicação).",
        candidate_count=len(documents),
        unit_count=len(units),
        units=units,
        membership_map=membership,
        representative_by_unit=rep_by_unit,
        document_to_unit=doc_unit,
        document_to_representative=doc_rep,
    )


def build_view_v1(documents: list[CandidateDocument]) -> ViewBuildResult:
    by_hash: dict[str, list[CandidateDocument]] = defaultdict(list)
    for doc in documents:
        by_hash[doc.body_sha256].append(doc)
    units = []
    membership: dict[str, list[str]] = {}
    rep_by_unit: dict[str, str] = {}
    doc_unit: dict[str, str] = {}
    doc_rep: dict[str, str] = {}
    unresolved = []
    for sha, members in sorted(by_hash.items(), key=lambda x: x[0]):
        rep = min(members, key=_rep_key)
        uid = f"v1_txt:{sha[:16]}"
        member_ids = sorted({m.record_id for m in members})
        if len(members) > 1:
            unresolved.append(
                {
                    "unit_id": uid,
                    "reason": "text_hash_collapse",
                    "member_count": len(members),
                    "sources": sorted({m.source for m in members}),
                }
            )
        units.append(
            {
                "unit_id": uid,
                "representative_id": rep.record_id,
                "representative_source": rep.source,
                "representative_publication_date": rep.data,
                "member_ids": member_ids,
                "body_sha256": sha,
                "selection_rule": "min(publication_date, source, record_id)",
            }
        )
        membership[uid] = member_ids
        rep_by_unit[uid] = rep.record_id
        for m in members:
            doc_unit[m.record_id] = uid
            doc_rep[m.record_id] = rep.record_id
    return ViewBuildResult(
        view_id="V1_global_text",
        policy_description="Um representante por hash de corpo (sensibilidade global).",
        candidate_count=len(documents),
        unit_count=len(units),
        units=units,
        membership_map=membership,
        representative_by_unit=rep_by_unit,
        unresolved_cases=unresolved,
        document_to_unit=doc_unit,
        document_to_representative=doc_rep,
    )


def build_view_v2(documents: list[CandidateDocument]) -> ViewBuildResult:
    by_key: dict[tuple[str, str], list[CandidateDocument]] = defaultdict(list)
    unknown_bucket: list[CandidateDocument] = []
    for doc in documents:
        if not doc.data:
            unknown_bucket.append(doc)
            continue
        by_key[(doc.body_sha256, doc.data[:10])].append(doc)
    units = []
    membership: dict[str, list[str]] = {}
    rep_by_unit: dict[str, str] = {}
    doc_unit: dict[str, str] = {}
    doc_rep: dict[str, str] = {}
    for (sha, day), members in sorted(by_key.items(), key=lambda x: (x[0][1], x[0][0])):
        rep = min(members, key=_rep_key)
        uid = f"v2_day:{day}:{sha[:12]}"
        member_ids = sorted({m.record_id for m in members})
        units.append(
            {
                "unit_id": uid,
                "representative_id": rep.record_id,
                "representative_source": rep.source,
                "representative_publication_date": day,
                "member_ids": member_ids,
                "body_sha256": sha,
            }
        )
        membership[uid] = member_ids
        rep_by_unit[uid] = rep.record_id
        for m in members:
            doc_unit[m.record_id] = uid
            doc_rep[m.record_id] = rep.record_id
    unresolved = []
    for doc in unknown_bucket:
        uid = f"v2_unk:{doc.record_id}"
        units.append(
            {
                "unit_id": uid,
                "representative_id": doc.record_id,
                "representative_source": doc.source,
                "representative_publication_date": None,
                "member_ids": [doc.record_id],
                "body_sha256": doc.body_sha256,
                "temporal_status": "unknown_date",
            }
        )
        membership[uid] = [doc.record_id]
        rep_by_unit[uid] = doc.record_id
        doc_unit[doc.record_id] = uid
        doc_rep[doc.record_id] = doc.record_id
        unresolved.append({"record_id": doc.record_id, "reason": "publication_date_missing"})
    return ViewBuildResult(
        view_id="V2_text_per_day",
        policy_description="Hash de corpo + data de inventário (republicações em dias distintos preservadas).",
        candidate_count=len(documents),
        unit_count=len(units),
        units=units,
        membership_map=membership,
        representative_by_unit=rep_by_unit,
        unresolved_cases=unresolved,
        document_to_unit=doc_unit,
        document_to_representative=doc_rep,
    )


def build_view_v2_normalized(documents: list[CandidateDocument]) -> ViewBuildResult:
    """V2 com dia civil derivado de proveniência institucional quando disponível."""
    by_key: dict[tuple[str, str], list[CandidateDocument]] = defaultdict(list)
    unknown_bucket: list[CandidateDocument] = []
    for doc in documents:
        day = doc.publication_day_view or doc.data
        if not day:
            unknown_bucket.append(doc)
            continue
        by_key[(doc.body_sha256, day[:10])].append(doc)
    units = []
    membership: dict[str, list[str]] = {}
    rep_by_unit: dict[str, str] = {}
    doc_unit: dict[str, str] = {}
    doc_rep: dict[str, str] = {}
    for (sha, day), members in sorted(by_key.items(), key=lambda x: (x[0][1], x[0][0])):
        rep = min(members, key=_rep_key)
        uid = f"v2n_day:{day}:{sha[:12]}"
        member_ids = sorted({m.record_id for m in members})
        units.append(
            _unit_record(
                unit_id=uid,
                representative=rep,
                member_ids=member_ids,
                normalization="publication_day_for_views",
            )
        )
        membership[uid] = member_ids
        rep_by_unit[uid] = rep.record_id
        for m in members:
            doc_unit[m.record_id] = uid
            doc_rep[m.record_id] = rep.record_id
    unresolved = []
    for doc in unknown_bucket:
        uid = f"v2n_unk:{doc.record_id}"
        units.append(_unit_record(unit_id=uid, representative=doc, member_ids=[doc.record_id], temporal_status="unknown_date"))
        membership[uid] = [doc.record_id]
        rep_by_unit[uid] = doc.record_id
        doc_unit[doc.record_id] = uid
        doc_rep[doc.record_id] = doc.record_id
        unresolved.append({"record_id": doc.record_id, "reason": "publication_date_missing"})
    return ViewBuildResult(
        view_id="V2_normalized_text_per_day",
        policy_description="Hash de corpo + dia civil normalizado (sidecar/UTC quando aplicável).",
        candidate_count=len(documents),
        unit_count=len(units),
        units=units,
        membership_map=membership,
        representative_by_unit=rep_by_unit,
        unresolved_cases=unresolved,
        document_to_unit=doc_unit,
        document_to_representative=doc_rep,
    )


def _classify_group_for_v3(group: dict[str, Any]) -> str:
    combo = str(group.get("source_combination") or "")
    records = list(group.get("records") or [])
    dates = [str(r.get("publication_date") or "")[:10] for r in records if r.get("publication_date")]
    span = 0
    if dates:
        try:
            parsed = [date.fromisoformat(d) for d in dates if len(d) == 10]
            if parsed:
                span = (max(parsed) - min(parsed)).days
        except ValueError:
            span = -1
    sha = str(group.get("text_sha256") or "")
    if sha == "21f2e9d4e0473a36e531e30893cd9e178350d832b38592ff45b6824dd99cc95c":
        return "possible_metadata_error"
    if combo == "cvm_ipe+sabesp_ri" and span <= 1:
        return "same_document_cross_channel"
    if combo == "cvm_ipe+sabesp_ri" and span <= 4:
        return "same_document_cross_channel"
    if span > 4:
        if span >= 300:
            return "document_version_relationship"
        return "distinct_event_same_content"
    if combo == "cvm_ipe" and len(records) > 1:
        return "possible_metadata_error"
    if combo == "infomoney":
        return "same_document_same_channel"
    return "unresolved_relationship"


def _classify_group_for_v3_evidence(
    group: dict[str, Any],
    *,
    doc_by_id: dict[str, CandidateDocument],
) -> str:
    """Só colapsa com evidência explícita de timestamp ou defasagem <= 1 dia normalizada."""
    heuristic = _classify_group_for_v3(group)
    if heuristic not in {"same_document_cross_channel", "same_document_same_channel"}:
        return heuristic
    records = list(group.get("records") or [])
    view_days: list[str] = []
    timestamp_hits = 0
    for rec in records:
        rid = str(rec.get("record_id") or "")
        doc = doc_by_id.get(rid)
        if doc and doc.publication_day_view:
            view_days.append(doc.publication_day_view[:10])
        if rec.get("publication_timestamp"):
            timestamp_hits += 1
    if not view_days:
        return "unresolved_relationship"
    try:
        parsed = [date.fromisoformat(d) for d in view_days if len(d) == 10]
        span = (max(parsed) - min(parsed)).days if parsed else 99
    except ValueError:
        span = 99
    if span <= 1 and (timestamp_hits > 0 or str(group.get("source_combination") or "").endswith("+sabesp_ri")):
        return heuristic
    return "distinct_event_same_content"


def _build_view_v3(
    documents: list[CandidateDocument],
    duplicate_groups: list[dict[str, Any]],
    *,
    view_id: str,
    policy_description: str,
    classify_fn,
    unit_prefix: str,
) -> ViewBuildResult:
    grouped: dict[str, dict[str, Any]] = {}
    for g in duplicate_groups:
        sha = str(g.get("text_sha256") or "")
        gid = f"{unit_prefix}_grp:{sha[:16]}"
        classification = classify_fn(g)
        member_ids = [
            str(r.get("record_id") or "").strip()
            for r in g.get("records") or []
            if str(r.get("record_id") or "").strip()
        ]
        grouped[gid] = {
            "classification": classification,
            "text_sha256": sha,
            "source_combination": g.get("source_combination"),
            "member_ids": member_ids,
        }
    doc_by_id = {d.record_id: d for d in documents}
    assigned: set[str] = set()
    units = []
    membership: dict[str, list[str]] = {}
    rep_by_unit: dict[str, str] = {}
    doc_unit: dict[str, str] = {}
    doc_rep: dict[str, str] = {}
    unresolved = []
    for gid, meta in sorted(grouped.items()):
        members = [doc_by_id[m] for m in meta["member_ids"] if m in doc_by_id]
        if not members:
            continue
        classification = str(meta["classification"])
        if classification == "unresolved_relationship":
            for m in members:
                uid = f"{unit_prefix}_unresolved:{m.record_id}"
                units.append(_unit_record(unit_id=uid, representative=m, member_ids=[m.record_id], classification=classification))
                membership[uid] = [m.record_id]
                rep_by_unit[uid] = m.record_id
                doc_unit[m.record_id] = uid
                doc_rep[m.record_id] = m.record_id
                assigned.add(m.record_id)
            unresolved.append({"group_id": gid, "classification": classification})
            continue
        if classification not in {
            "same_document_cross_channel",
            "same_document_same_channel",
        }:
            for m in members:
                uid = f"{unit_prefix}_split:{m.record_id}"
                units.append(_unit_record(unit_id=uid, representative=m, member_ids=[m.record_id], classification=classification))
                membership[uid] = [m.record_id]
                rep_by_unit[uid] = m.record_id
                doc_unit[m.record_id] = uid
                doc_rep[m.record_id] = m.record_id
                assigned.add(m.record_id)
            unresolved.append({"group_id": gid, "classification": classification})
            continue
        rep = min(members, key=_rep_key)
        mids = sorted({m.record_id for m in members})
        units.append(
            _unit_record(
                unit_id=gid,
                representative=rep,
                member_ids=mids,
                classification=classification,
                text_sha256=meta.get("text_sha256"),
            )
        )
        membership[gid] = mids
        rep_by_unit[gid] = rep.record_id
        for m in members:
            doc_unit[m.record_id] = gid
            doc_rep[m.record_id] = rep.record_id
            assigned.add(m.record_id)
    for doc in documents:
        if doc.record_id in assigned:
            continue
        uid = f"{unit_prefix}_solo:{doc.record_id}"
        units.append(_unit_record(unit_id=uid, representative=doc, member_ids=[doc.record_id], classification="singleton"))
        membership[uid] = [doc.record_id]
        rep_by_unit[uid] = doc.record_id
        doc_unit[doc.record_id] = uid
        doc_rep[doc.record_id] = doc.record_id
    return ViewBuildResult(
        view_id=view_id,
        policy_description=policy_description,
        candidate_count=len(documents),
        unit_count=len(units),
        units=units,
        membership_map=membership,
        representative_by_unit=rep_by_unit,
        unresolved_cases=unresolved,
        document_to_unit=doc_unit,
        document_to_representative=doc_rep,
    )


def build_view_v3(
    documents: list[CandidateDocument],
    duplicate_groups: list[dict[str, Any]],
) -> ViewBuildResult:
    """Alias B.40 — mesma política heurística V3_H."""
    return build_view_v3_heuristic(documents, duplicate_groups)


def build_view_v3_heuristic(
    documents: list[CandidateDocument],
    duplicate_groups: list[dict[str, Any]],
) -> ViewBuildResult:
    return _build_view_v3(
        documents,
        duplicate_groups,
        view_id="V3_H_informational_unit_heuristic",
        policy_description="Agrupamento heurístico (defasagem e combinação de fontes).",
        classify_fn=_classify_group_for_v3,
        unit_prefix="v3h",
    )


def build_view_v3_evidence(
    documents: list[CandidateDocument],
    duplicate_groups: list[dict[str, Any]],
) -> ViewBuildResult:
    doc_by_id = {d.record_id: d for d in documents}

    def _classify(group: dict[str, Any]) -> str:
        return _classify_group_for_v3_evidence(group, doc_by_id=doc_by_id)

    return _build_view_v3(
        documents,
        duplicate_groups,
        view_id="V3_E_informational_unit_evidence",
        policy_description="Colapso só com evidência temporal explícita (timestamp ou dia normalizado ≤1).",
        classify_fn=_classify,
        unit_prefix="v3e",
    )


def build_view_v4(
    documents: list[CandidateDocument],
    *,
    official_ids: set[str],
    population_ids: set[str],
    definitive_ids: set[str],
    candidate_by_id: dict[str, CandidateDocument],
) -> ViewBuildResult:
    units = []
    membership: dict[str, list[str]] = {}
    rep_by_unit: dict[str, str] = {}
    doc_unit: dict[str, str] = {}
    doc_rep: dict[str, str] = {}
    unresolved = []
    all_historical = official_ids | population_ids | definitive_ids
    for hid in sorted(all_historical):
        cand = candidate_by_id.get(hid)
        if cand is None:
            units.append(
                {
                    "unit_id": f"v4_hist:{hid}",
                    "historical_id": hid,
                    "compatibility": "historical_only",
                    "member_ids": [],
                }
            )
            membership[f"v4_hist:{hid}"] = []
            unresolved.append({"historical_id": hid, "reason": "candidate_only_absent"})
            continue
        compat = "exact_identity_exact_text"
        units.append(
            {
                "unit_id": f"v4_cmp:{hid}",
                "historical_id": hid,
                "representative_id": hid,
                "compatibility": compat,
                "member_ids": [hid],
                "in_official_v2": hid in official_ids,
                "in_population_475": hid in population_ids,
                "in_definitive_120": hid in definitive_ids,
            }
        )
        uid = f"v4_cmp:{hid}"
        membership[uid] = [hid]
        rep_by_unit[uid] = hid
        doc_unit[hid] = uid
        doc_rep[hid] = hid
    return ViewBuildResult(
        view_id="V4_historical_compatibility",
        policy_description="Correspondência candidato ↔ universos históricos (v2, população, DEFINITIVE).",
        candidate_count=len(documents),
        unit_count=len(units),
        units=units,
        membership_map=membership,
        representative_by_unit=rep_by_unit,
        unresolved_cases=unresolved,
        document_to_unit=doc_unit,
        document_to_representative=doc_rep,
    )


def build_all_views(
    *,
    inv: dict[str, Any],
    duplicate_groups: list[dict[str, Any]],
    official_ids: set[str],
    population_ids: set[str],
    definitive_ids: set[str],
    input_stamp: str,
    input_sha256: str,
    generated_at: str,
) -> dict[str, Any]:
    cvm_index, ri_index = load_sidecar_indices_for_inventory(inv)
    documents = load_candidate_documents_from_inventory(inv, cvm_index=cvm_index, ri_index=ri_index)
    by_id = {d.record_id: d for d in documents}
    v0 = build_view_v0(documents)
    v1 = build_view_v1(documents)
    v2 = build_view_v2(documents)
    v2n = build_view_v2_normalized(documents)
    v3h = build_view_v3_heuristic(documents, duplicate_groups)
    v3e = build_view_v3_evidence(documents, duplicate_groups)
    v4 = build_view_v4(
        documents,
        official_ids=official_ids,
        population_ids=population_ids,
        definitive_ids=definitive_ids,
        candidate_by_id=by_id,
    )
    return {
        "documents_loaded": len(documents),
        "views": {
            "V0": v0.manifest_payload(
                input_stamp=input_stamp, input_sha256=input_sha256, generated_at=generated_at
            ),
            "V1": v1.manifest_payload(
                input_stamp=input_stamp, input_sha256=input_sha256, generated_at=generated_at
            ),
            "V2": v2.manifest_payload(
                input_stamp=input_stamp, input_sha256=input_sha256, generated_at=generated_at
            ),
            "V2norm": v2n.manifest_payload(
                input_stamp=input_stamp, input_sha256=input_sha256, generated_at=generated_at
            ),
            "V3_H": v3h.manifest_payload(
                input_stamp=input_stamp, input_sha256=input_sha256, generated_at=generated_at
            ),
            "V3_E": v3e.manifest_payload(
                input_stamp=input_stamp, input_sha256=input_sha256, generated_at=generated_at
            ),
            "V4": v4.manifest_payload(
                input_stamp=input_stamp, input_sha256=input_sha256, generated_at=generated_at
            ),
        },
        "builders": {
            "V0": v0,
            "V1": v1,
            "V2": v2,
            "V2norm": v2n,
            "V3_H": v3h,
            "V3_E": v3e,
            "V4": v4,
        },
    }