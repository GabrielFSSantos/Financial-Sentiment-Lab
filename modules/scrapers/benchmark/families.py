"""Famílias documentais CVM–RI por evidência de hash textual."""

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

# Pares reportados pela auditoria externa (pré-verificação).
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


def reconcile_cvm_ri_families() -> dict[str, Any]:
    cvm = _load_rows(_CVM_RUN, "cvm_ipe.csv")
    ri = _load_rows(_RI_RUN, "sabesp_ri.csv")
    families: list[dict[str, Any]] = []
    verified_pairs: list[dict[str, Any]] = []

    for idx, (cvm_id, ri_id) in enumerate(_AUDIT_PAIRS, start=1):
        c_row = cvm.get(cvm_id)
        r_row = ri.get(ri_id)
        c_hash = _text_hash(c_row) if c_row else ""
        r_hash = _text_hash(r_row) if r_row else ""
        same_text = bool(c_hash and c_hash == r_hash)
        relation = "document_mirror_text_exact" if same_text else "family_candidate_unconfirmed"
        family_id = f"fam_cvm_ri_{idx:02d}"
        entry = {
            "family_id": family_id,
            "relation": relation,
            "members": [
                {
                    "id": cvm_id,
                    "source": "cvm_ipe",
                    "url": (c_row or {}).get("url", ""),
                    "csv_data": (c_row or {}).get("data", ""),
                    "text_sha256": c_hash,
                },
                {
                    "id": ri_id,
                    "source": "sabesp_ri",
                    "url": (r_row or {}).get("url", ""),
                    "csv_data": (r_row or {}).get("data", ""),
                    "text_sha256": r_hash,
                },
            ],
            "temporal_note": (
                "csv_data pode divergir entre canais; usar delivery_date/protocolo CVM e metadados RI"
            ),
        }
        families.append(entry)
        verified_pairs.append(
            {
                "cvm_id": cvm_id,
                "ri_id": ri_id,
                "text_hash_equal": same_text,
                "cvm_data": (c_row or {}).get("data"),
                "ri_data": (r_row or {}).get("data"),
            }
        )

    text_index: dict[str, list[dict[str, str]]] = {}
    for rid, row in cvm.items():
        h = _text_hash(row)
        if h:
            text_index.setdefault(h, []).append({"id": rid, "source": "cvm_ipe"})
    for rid, row in ri.items():
        h = _text_hash(row)
        if h:
            text_index.setdefault(h, []).append({"id": rid, "source": "sabesp_ri"})

    cross_channel_dupes = [
        {"text_sha256": h, "members": members}
        for h, members in text_index.items()
        if len(members) > 1
        and len({m["source"] for m in members}) > 1
    ]

    return {
        "schema_version": "cvm_ri_document_families_v1",
        "cvm_run": _CVM_RUN,
        "ri_run": _RI_RUN,
        "physical_records": len(cvm) + len(ri),
        "distinct_text_hashes": len(text_index),
        "verified_audit_pairs": verified_pairs,
        "families": families,
        "cross_channel_text_duplicates": cross_channel_dupes,
    }