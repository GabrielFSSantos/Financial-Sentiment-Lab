"""Famílias documentais — geração dinâmica + regressões CVM–RI."""

from __future__ import annotations

import csv
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

from modules.scrapers import PROJECT_ROOT

_CVM_RUN = "wave_b_cvm_pipeline_20261206b"
_RI_RUN = "wave_b_ri_identity_revalidated_20261206"

_AUDIT_PAIRS: list[tuple[str, str]] = [
    ("cvm_ipe_b0d1c6eae1e7", "sabesp_ri_15f99fde925e"),
    ("cvm_ipe_574c2e9c3cbf", "sabesp_ri_6fd8e3acc1f8"),
    ("cvm_ipe_486e512fcd8c", "sabesp_ri_2cfddb844583"),
    ("cvm_ipe_2c8beb5a7c70", "sabesp_ri_16503f3ceb81"),
    ("cvm_ipe_96a004b5157e", "sabesp_ri_07a900d213fb"),
]


def _load_rows(run_id: str, csv_name: str) -> dict[str, dict[str, str]]:
    path = (
        PROJECT_ROOT
        / f"data/campaigns/sabesp_expansao_2026/scrapers/runs/{run_id}/raw/{csv_name}"
    )
    try:
        csv.field_size_limit(min(sys.maxsize, 10_000_000))
    except OverflowError:
        csv.field_size_limit(10_000_000)
    out: dict[str, dict[str, str]] = {}
    with path.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            rid = str(row.get("id", ""))
            if rid:
                out[rid] = row
    return out


def _text_hash(row: dict[str, str]) -> str:
    body = (row.get("noticia") or "").strip()
    return hashlib.sha256(body.encode("utf-8")).hexdigest() if body else ""


def _stable_family_id(member_ids: list[str]) -> str:
    anchor = sorted(member_ids)[0]
    digest = hashlib.sha256(anchor.encode("utf-8")).hexdigest()[:16]
    return f"fam_txt_{digest}"


def _relation_for_members(members: list[dict[str, str]]) -> str:
    sources = {m["source"] for m in members}
    if len(members) == 2 and sources == {"cvm_ipe", "sabesp_ri"}:
        return "document_mirror_text_exact"
    if len(sources) == 1:
        return "duplicate_text_within_source"
    return "text_hash_group_cross_source"


def _merge_run_csvs(run_ids: list[str], csv_name: str) -> dict[str, dict[str, str]]:
    merged: dict[str, dict[str, str]] = {}
    for run_id in run_ids:
        rows = _load_rows(run_id, csv_name)
        for rid, row in rows.items():
            if rid not in merged:
                merged[rid] = dict(row)
                merged[rid]["_run_id"] = run_id
            else:
                merged[rid].setdefault("_alternate_runs", []).append(run_id)
    return merged


def reconcile_cvm_ri_families(
    *,
    cvm_runs: list[str] | None = None,
    ri_runs: list[str] | None = None,
    extra_records: dict[str, dict[str, str]] | None = None,
) -> dict[str, Any]:
    cvm_run_list = cvm_runs or [_CVM_RUN]
    ri_run_list = ri_runs or [_RI_RUN]
    cvm = _merge_run_csvs(cvm_run_list, "cvm_ipe.csv")
    ri = _merge_run_csvs(ri_run_list, "sabesp_ri.csv")
    all_rows: dict[str, dict[str, str]] = {**cvm, **ri}
    if extra_records:
        all_rows.update(extra_records)

    verified_pairs: list[dict[str, Any]] = []
    for cvm_id, ri_id in _AUDIT_PAIRS:
        c_row = cvm.get(cvm_id)
        r_row = ri.get(ri_id)
        c_hash = _text_hash(c_row) if c_row else ""
        r_hash = _text_hash(r_row) if r_row else ""
        verified_pairs.append(
            {
                "cvm_id": cvm_id,
                "ri_id": ri_id,
                "text_hash_equal": bool(c_hash and c_hash == r_hash),
                "cvm_data": (c_row or {}).get("data"),
                "ri_data": (r_row or {}).get("data"),
            }
        )

    text_index: dict[str, list[dict[str, str]]] = {}
    for rid, row in all_rows.items():
        source = "cvm_ipe" if rid in cvm else "sabesp_ri" if rid in ri else str(row.get("fonte", "unknown"))
        if rid in cvm:
            source = "cvm_ipe"
        elif rid in ri:
            source = "sabesp_ri"
        h = _text_hash(row)
        if not h:
            continue
        text_index.setdefault(h, []).append({"id": rid, "source": source, "url": row.get("url", "")})

    families: list[dict[str, Any]] = []
    for text_hash, members in sorted(text_index.items(), key=lambda x: x[0]):
        if len(members) < 2:
            continue
        member_ids = [m["id"] for m in members]
        family_id = _stable_family_id(member_ids)
        families.append(
            {
                "family_id": family_id,
                "text_sha256": text_hash,
                "relation": _relation_for_members(members),
                "members": members,
                "temporal_note": (
                    "Datas por canal podem divergir; não usar csv_data como evento único"
                ),
            }
        )

    cross_channel_dupes = [
        {"text_sha256": h, "members": members}
        for h, members in text_index.items()
        if len(members) > 1 and len({m["source"] for m in members}) > 1
    ]

    return {
        "schema_version": "cvm_ri_document_families_v2",
        "cvm_runs": cvm_run_list,
        "ri_runs": ri_run_list,
        "physical_records": len(cvm) + len(ri),
        "distinct_text_hashes": len(text_index),
        "preliminary_distinct_after_partial_and_mirrors_note": (
            "43 físicos; 38 hashes textuais; 2 CVM parciais fora das 5 famílias espelho; "
            "36 textos potencialmente aproveitáveis condicionados a completude"
        ),
        "verified_audit_pairs": verified_pairs,
        "families": families,
        "cross_channel_text_duplicates": cross_channel_dupes,
    }