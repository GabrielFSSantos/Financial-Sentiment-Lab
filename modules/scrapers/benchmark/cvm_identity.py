"""Vinculação determinística CVM IPE: stable_id ↔ record_id ↔ revalidação."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

from modules.scrapers import PROJECT_ROOT

_CVM_ID_PREFIX = "cvm_ipe_"
_RAD_PROTO = re.compile(r"numProtocolo=(\d+)", re.I)


def record_id_from_stable_id(stable_id: str) -> str:
    digest = hashlib.sha256(stable_id.encode("utf-8")).hexdigest()[:12]
    return f"{_CVM_ID_PREFIX}{digest}"


def stable_id_from_record_id(record_id: str) -> str | None:
    if not record_id.startswith(_CVM_ID_PREFIX):
        return None
    return None  # one-way from stable_id; reverse only via index


def _index_revalidation_documents(
    documents: list[dict[str, Any]],
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    by_stable: dict[str, dict[str, Any]] = {}
    by_record_id: dict[str, dict[str, Any]] = {}
    for doc in documents:
        sid = str(doc.get("stable_id") or "").strip()
        if not sid:
            continue
        enriched = dict(doc)
        enriched["expected_record_id"] = record_id_from_stable_id(sid)
        by_stable[sid] = enriched
        by_record_id[enriched["expected_record_id"]] = enriched
    return by_stable, by_record_id


def load_revalidation_index(path: Path) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    """Índices por stable_id e por record_id esperado."""
    if not path.is_file():
        return {}, {}
    data = json.loads(path.read_text(encoding="utf-8"))
    return _index_revalidation_documents(list(data.get("documents") or []))


def _collection_row_to_revalidation_doc(row: dict[str, Any]) -> dict[str, Any]:
    struct = str(row.get("structural_revalidation") or "")
    if "complete" in struct:
        status = "complete"
    elif "partial" in struct:
        status = "partial"
    else:
        status = "unknown"
    return {
        "stable_id": row.get("stable_id"),
        "protocol": row.get("protocol"),
        "delivery_date": row.get("delivery_date") or row.get("csv_data"),
        "status": status,
        "documental_len": row.get("documental_len"),
        "provenance": "cvm_revalidated_collection",
    }


def load_merged_revalidation_index(
    *paths: Path,
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]], list[dict[str, str]]]:
    """Mescla revalidação PDF histórica com coleções vinculadas por record_id."""
    merged_docs: dict[str, dict[str, Any]] = {}
    conflicts: list[dict[str, str]] = []
    for path in paths:
        if not path.is_file():
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        schema = str(data.get("schema_version") or "")
        if "cvm_revalidated_collection" in schema:
            for row in data.get("documents") or []:
                rid = str(row.get("id") or "").strip()
                if not rid:
                    continue
                doc = _collection_row_to_revalidation_doc(row)
                prior = merged_docs.get(rid)
                if prior and prior.get("stable_id") and doc.get("stable_id"):
                    if str(prior.get("stable_id")) != str(doc.get("stable_id")):
                        conflicts.append(
                            {
                                "record_id": rid,
                                "path": path.as_posix(),
                                "reason": "stable_id_conflict",
                            }
                        )
                        continue
                merged_docs[rid] = doc
            continue
        for doc in data.get("documents") or []:
            sid = str(doc.get("stable_id") or "").strip()
            if not sid:
                continue
            enriched = dict(doc)
            enriched["expected_record_id"] = record_id_from_stable_id(sid)
            rid = enriched["expected_record_id"]
            prior = merged_docs.get(rid)
            if prior and str(prior.get("stable_id", "")) != sid:
                conflicts.append(
                    {"record_id": rid, "path": path.as_posix(), "reason": "stable_id_conflict"}
                )
                continue
            merged_docs[rid] = enriched
    by_stable: dict[str, dict[str, Any]] = {}
    by_record_id: dict[str, dict[str, Any]] = {}
    for rid, doc in merged_docs.items():
        if doc.get("stable_id"):
            by_stable[str(doc["stable_id"])] = doc
        by_record_id[rid] = doc
    return by_stable, by_record_id, conflicts


def link_csv_row_to_revalidation(
    *,
    row_id: str,
    url: str,
    by_record_id: dict[str, dict[str, Any]],
    by_stable: dict[str, dict[str, Any]],
) -> tuple[dict[str, Any] | None, str]:
    """Retorna documento de revalidação e método de ligação."""
    rid = (row_id or "").strip()
    if rid and rid in by_record_id:
        return by_record_id[rid], "record_id_stable_hash"

    rad_match = _RAD_PROTO.search(url or "")
    if rad_match:
        rad_digits = rad_match.group(1)
        for doc in by_stable.values():
            proto = str(doc.get("protocol") or "")
            digits = re.sub(r"\D", "", proto)
            if digits and rad_digits in digits:
                return doc, "rad_protocol_hint_unconfirmed"

    return None, "unlinked"


def structural_status_from_revalidation(
    doc: dict[str, Any] | None,
    *,
    link_method: str = "",
) -> str:
    if link_method == "rad_protocol_hint_unconfirmed":
        return "identity_unconfirmed"
    if not doc:
        return "pdf_revalidation_unlinked"
    st = str(doc.get("status", ""))
    if st == "complete":
        return "pdf_complete_revalidation"
    if st == "partial":
        return "pdf_partial_revalidation"
    return f"pdf_{st or 'unknown'}"


def build_link_report(
    *,
    csv_path: Path,
    revalidation_path: Path,
) -> dict[str, Any]:
    import csv
    import sys

    by_stable, by_record_id = load_revalidation_index(revalidation_path)
    try:
        csv.field_size_limit(min(sys.maxsize, 10_000_000))
    except OverflowError:
        csv.field_size_limit(10_000_000)

    rows: list[dict[str, Any]] = []
    methods: dict[str, int] = {}
    mismatches: list[dict[str, str]] = []

    with csv_path.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            rid = str(row.get("id", ""))
            url = str(row.get("url", ""))
            doc, method = link_csv_row_to_revalidation(
                row_id=rid,
                url=url,
                by_record_id=by_record_id,
                by_stable=by_stable,
            )
            methods[method] = methods.get(method, 0) + 1
            if doc and doc.get("expected_record_id") != rid:
                mismatches.append(
                    {"csv_id": rid, "expected_record_id": doc.get("expected_record_id", "")}
                )
            rows.append(
                {
                    "id": rid,
                    "link_method": method,
                    "stable_id": (doc or {}).get("stable_id"),
                    "protocol": (doc or {}).get("protocol"),
                    "delivery_date": (doc or {}).get("delivery_date"),
                    "structural_revalidation": structural_status_from_revalidation(
                        doc, link_method=method
                    ),
                    "documental_len": (doc or {}).get("documental_len"),
                }
            )

    linked = sum(1 for r in rows if r["link_method"] == "record_id_stable_hash")
    return {
        "csv": csv_path.relative_to(PROJECT_ROOT).as_posix() if csv_path.is_file() else str(csv_path),
        "revalidation": revalidation_path.relative_to(PROJECT_ROOT).as_posix(),
        "rows": len(rows),
        "linked_by_record_id": linked,
        "link_methods": methods,
        "id_mismatches": mismatches,
        "documents": rows,
    }