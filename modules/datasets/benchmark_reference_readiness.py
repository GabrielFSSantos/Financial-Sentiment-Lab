"""Prontidão da referência humana histórica (B.44)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from modules.datasets.scripts.run_scientific_consolidation_b42 import _formation_root, _load_ids_from_csv
from modules.datasets.scientific_corpus_views import (
    load_candidate_documents_from_inventory,
    load_sidecar_indices_for_inventory,
)
from modules.scrapers import PROJECT_ROOT


def _classification(state: str) -> str:
    mapping = {
        "exact_identity_exact_frozen_text": "exact_match",
        "same_identity_body_drift": "body_drift",
        "historical_only": "missing_in_candidate",
    }
    return mapping.get(state, "insufficient_evidence")


def build_benchmark_reference_readiness(
    inv: dict[str, Any],
    crosswalk_private: dict[str, Any],
    *,
    stamp: str,
    wave: str = "B44",
) -> dict[str, Any]:
    formation = _formation_root()
    cvm, ri = load_sidecar_indices_for_inventory(inv)
    documents = load_candidate_documents_from_inventory(inv, cvm_index=cvm, ri_index=ri)
    doc_by_id = {d.record_id: d for d in documents}
    rows = crosswalk_private.get("rows") or []
    definitive_drifts: list[dict[str, Any]] = []
    definitive_missing: list[dict[str, Any]] = []
    for row in rows:
        if str(row.get("universe")) != "definitive_120":
            continue
        hid = str(row.get("historical_id") or row.get("id") or "")
        compat = str(row.get("compatibility") or row.get("state") or "")
        if compat == "same_identity_body_drift":
            cand = doc_by_id.get(hid)
            definitive_drifts.append(
                {
                    "historical_id": hid,
                    "classification": _classification(compat),
                    "candidate_body_sha256": getattr(cand, "body_sha256", None),
                }
            )
        elif compat == "historical_only":
            definitive_missing.append({"historical_id": hid, "classification": "missing_in_candidate"})
    campaign_state = {
        "definitive_manifest_present": False,
        "annotation_rows_present": False,
        "label_files_detected": 0,
    }
    def_path = formation / "plans/mestrado_iti/sampling_manifest_OFFICIAL_20261202_DEFINITIVE.json"
    if def_path.is_file():
        campaign_state["definitive_manifest_present"] = True
        campaign_state["definitive_sample_size"] = len(_load_json_ids(def_path))
    rot_dir = formation / "deliverables/rotulacao_sheets/official_120"
    label_rows_total = 0
    label_rows_with_sentiment = 0
    if rot_dir.is_dir():
        import csv

        files = list(rot_dir.glob("rotulacao-*.csv"))
        campaign_state["label_files_detected"] = len(files)
        for path in files:
            with path.open(encoding="utf-8", newline="") as handle:
                for row in csv.DictReader(handle):
                    label_rows_total += 1
                    if str(row.get("sentimento") or row.get("label") or "").strip():
                        label_rows_with_sentiment += 1
        campaign_state["annotation_rows_present"] = label_rows_total > 0
    campaign_state["annotation_rows_counted"] = label_rows_total
    campaign_state["annotation_rows_with_label"] = label_rows_with_sentiment
    official_csv = PROJECT_ROOT / "data/campaigns/sabesp_mestrado/datasets/releases/corpus_official_v2.csv"
    official_ids = _load_ids_from_csv(official_csv, "id") if official_csv.is_file() else set()
    return {
        "schema_version": "benchmark_reference_readiness_v1",
        "wave": wave,
        "stamp": stamp,
        "universe_summary": crosswalk_private.get("per_universe_counts") or {},
        "definitive_120": {
            "drift_count": len(definitive_drifts),
            "missing_count": len(definitive_missing),
            "exact_count": crosswalk_private.get("per_universe_counts", {})
            .get("definitive_120", {})
            .get("exact_identity_exact_frozen_text", 0),
            "drift_samples": definitive_drifts[:15],
            "missing_ids": [m["historical_id"] for m in definitive_missing],
        },
        "official_v2_ids_in_release": len(official_ids),
        "human_reference_layers": {
            "exploratory_benchmark_100": "docs/research_trail/benchmark lineage (exploratory)",
            "definitive_official_120": "sampling_manifest_OFFICIAL_20261202_DEFINITIVE",
            "effective_labels": "partial — ver planilhas official_120 na harness",
            "complementary_future_sample": "not_drawn",
        },
        "campaign_annotation_state": campaign_state,
        "recommended_strategy": "preserve_historical_benchmark_plus_future_complement",
        "automatic_label_transfer": False,
    }


def _load_json_ids(path: Path) -> set[str]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return {str(x) for x in data.get("news_ids") or data.get("sample") or []}


def build_pertinence_review_readiness_b45(
    pertinence_rows: list[dict[str, Any]],
    *,
    stamp: str,
    include_document_text: bool = False,
    wave: str = "B45",
) -> dict[str, Any]:
    base = build_pertinence_review_readiness_b44(pertinence_rows, stamp=stamp, wave=wave)
    public_docs = []
    for row in base.get("documents") or []:
        slim = {k: v for k, v in row.items() if k not in {"noticia", "body", "frozen_review_text"}}
        if not include_document_text:
            slim["title"] = str(slim.get("title") or "")[:240]
        public_docs.append(slim)
    base["documents"] = public_docs
    base["queue"] = public_docs
    base["public_text_redacted"] = not include_document_text
    base["schema_version"] = "pertinence_review_readiness_v3"
    return base


def materialize_pertinence_private_instrument(
    pertinence_rows: list[dict[str, Any]],
    *,
    stamp: str,
    wave: str = "B45",
) -> dict[str, Any]:
    """Instrumento privado harness — metadados, sem corpo integral."""
    enriched = build_pertinence_review_readiness_b44(
        pertinence_rows, stamp=stamp, wave=wave
    ).get("documents") or []
    items = []
    for idx, row in enumerate(
        sorted(enriched, key=lambda r: str(r.get("record_id") or "")), start=1
    ):
        items.append(
            {
                "review_item_id": f"PERT-{idx:04d}",
                "document_id": row.get("record_id"),
                "title": str(row.get("title") or "")[:240],
                "publication_date": row.get("publication_date"),
                "publication_date_provenance": row.get("publication_date_source"),
                "source": row.get("source"),
                "body_sha256": row.get("body_sha256"),
                "pertinence_reason_code": row.get("pertinence_reason_code") or row.get("review_reason"),
                "human_review_required": True,
                "full_text_instrument": "withheld_private_harness",
            }
        )
    return {
        "schema_version": "pertinence_human_review_instrument_materialized_v1",
        "wave": wave,
        "stamp": stamp,
        "count": len(items),
        "items": items,
    }


def build_pertinence_review_readiness_b44(
    pertinence_rows: list[dict[str, Any]],
    *,
    stamp: str,
    wave: str = "B44",
) -> dict[str, Any]:
    expected_ids = {str(r.get("record_id")) for r in pertinence_rows if r.get("record_id")}
    reason_counts: dict[str, int] = {}
    enriched = []
    for row in pertinence_rows:
        bucket = str(row.get("review_reason") or "")
        code = "PERTINENCE_INVENTORY_REVIEW"
        if bucket.startswith("pertinence_bucket:"):
            code = f"BUCKET_{bucket.split(':', 1)[1].upper()}"
        elif "extraction" in bucket.lower():
            code = "EXTRACTION_FAILURE_SUSPECTED"
        elif not row.get("body_sha256"):
            code = "BODY_HASH_UNAVAILABLE"
        reason_counts[code] = reason_counts.get(code, 0) + 1
        enriched.append({**row, "pertinence_reason_code": code, "generic_reason_replaced": bucket == "pertinence_review"})
    instrument_template = {
        "schema_version": "pertinence_human_review_instrument_v1",
        "fields": [
            "review_item_id",
            "document_id",
            "title",
            "frozen_review_text",
            "publication_date",
            "publication_date_provenance",
            "source",
            "eligibility_question",
            "review_decision",
            "reason_code",
            "reviewer_confidence",
            "justification",
            "abstention",
            "adjudication_required",
        ],
        "distribution": "authorized_environment_only",
    }
    return {
        "schema_version": "pertinence_review_readiness_v2",
        "wave": wave,
        "stamp": stamp,
        "count": len(enriched),
        "expected_count": 202,
        "id_set_complete": len(enriched) == 202,
        "reason_code_counts": reason_counts,
        "review_instrument_template": instrument_template,
        "documents": enriched,
        "queue": enriched,
        "documents_id_set_sha256": None
        if not expected_ids
        else __import__("hashlib").sha256(
            "|".join(sorted(expected_ids)).encode()
        ).hexdigest(),
    }