"""Prontidão da referência humana histórica (B.44+)."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any

from modules.datasets.scripts.run_scientific_consolidation_b42 import _formation_root, _load_ids_from_csv
from modules.datasets.scientific_corpus_views import (
    _lookup_csv_row,
    load_candidate_documents_from_inventory,
    load_sidecar_indices_for_inventory,
)
from modules.datasets.annotation_eligibility import frozen_text_sha256
from modules.scrapers import PROJECT_ROOT

_OFFICIAL_ANNOTATION_COLUMNS = (
    "rotulo",
    "tipologia",
    "caso_ambiguo",
    "status_link_acesso",
    "comentarios",
    "versao_protocolo",
)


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
    annotation_audit = _parse_official_annotation_files(rot_dir) if rot_dir.is_dir() else {}
    campaign_state["label_files_detected"] = annotation_audit.get("label_files_detected", 0)
    label_rows_total = int(annotation_audit.get("annotation_rows_counted") or 0)
    label_rows_with_sentiment = int(annotation_audit.get("annotation_rows_with_rotulo") or 0)
    campaign_state["annotation_rows_present"] = label_rows_total > 0
    campaign_state["annotation_rows_counted"] = label_rows_total
    campaign_state["annotation_rows_with_label"] = label_rows_with_sentiment
    campaign_state["official_annotation_audit"] = annotation_audit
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


def _parse_official_annotation_files(rot_dir: Path) -> dict[str, Any]:
    import csv

    files = sorted(rot_dir.glob("rotulacao-*.csv"))
    per_column_nonempty: dict[str, int] = {c: 0 for c in _OFFICIAL_ANNOTATION_COLUMNS}
    rotulador_counts: dict[str, int] = {}
    rows_total = 0
    rows_with_rotulo = 0
    for path in files:
        with path.open(encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                rows_total += 1
                rot = str(row.get("rotulo") or row.get("sentimento") or row.get("label") or "").strip()
                if rot:
                    rows_with_rotulo += 1
                who = str(row.get("rotulador") or "unknown").strip()
                rotulador_counts[who] = rotulador_counts.get(who, 0) + 1
                for col in _OFFICIAL_ANNOTATION_COLUMNS:
                    if str(row.get(col) or "").strip():
                        per_column_nonempty[col] += 1
    return {
        "label_files_detected": len(files),
        "annotation_rows_counted": rows_total,
        "annotation_rows_with_rotulo": rows_with_rotulo,
        "judgment_columns": _OFFICIAL_ANNOTATION_COLUMNS,
        "nonempty_by_column": per_column_nonempty,
        "rotulador_row_counts": rotulador_counts,
        "definitive_vs_exploratory": {
            "definitive_official_120": "deliverables/rotulacao_sheets/official_120",
            "exploratory_benchmark": "docs/research_trail benchmark lineage",
            "separation_preserved": True,
        },
    }


def build_pertinence_review_readiness_b46(
    pertinence_rows: list[dict[str, Any]],
    *,
    stamp: str,
    private_manifest: dict[str, Any],
    wave: str = "B46",
) -> dict[str, Any]:
    base = build_pertinence_review_readiness_b45(
        pertinence_rows, stamp=stamp, include_document_text=False, wave=wave
    )
    base["schema_version"] = "pertinence_review_readiness_v4"
    base["private_materialization_manifest"] = {
        "count": private_manifest.get("count"),
        "items_sha256": private_manifest.get("items_sha256"),
        "id_set_sha256": private_manifest.get("id_set_sha256"),
        "manifest_path": private_manifest.get("manifest_path"),
        "instrument_path": private_manifest.get("instrument_path"),
        "storage_tier": "authorized_local_state",
    }
    return base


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


def materialize_pertinence_authorized_private(
    pertinence_rows: list[dict[str, Any]],
    *,
    stamp: str,
    wave: str = "B46",
    state_root: Path | None = None,
) -> dict[str, Any]:
    """Instrumento com `frozen_review_text` em path local autorizado (~/.local/state)."""
    root = state_root or Path(
        os.environ.get(
            "FSL_PERTINENCE_PRIVATE_ROOT",
            Path.home() / ".local/state/financial-sentiment-lab/pertinence",
        )
    )
    root.mkdir(parents=True, exist_ok=True)
    enriched = build_pertinence_review_readiness_b44(
        pertinence_rows, stamp=stamp, wave=wave
    ).get("documents") or []
    manifest_items: list[dict[str, Any]] = []
    instrument_path = root / f"pertinence_instrument_{wave.lower()}_{stamp}.jsonl"
    with instrument_path.open("w", encoding="utf-8") as handle:
        for idx, row in enumerate(
            sorted(enriched, key=lambda r: str(r.get("record_id") or "")), start=1
        ):
            title = str(row.get("title") or "")
            csv_row = _lookup_csv_row(
                campaign_id="sabesp_expansao_2026",
                run_id=str(row.get("run_id") or ""),
                source=str(row.get("source") or ""),
                record_id=str(row.get("record_id") or ""),
            )
            body = str(
                (csv_row or {}).get("noticia")
                or row.get("noticia")
                or row.get("body")
                or ""
            )
            frozen = f"{title}\n\n{body}".strip()
            item = {
                "review_item_id": f"PERT-{idx:04d}",
                "document_id": row.get("record_id"),
                "title": title[:240],
                "frozen_review_text_sha256": frozen_text_sha256(title, body) if frozen else None,
                "publication_date": row.get("publication_date"),
                "publication_date_provenance": row.get("publication_date_source"),
                "source": row.get("source"),
                "pertinence_reason_code": row.get("pertinence_reason_code") or row.get("review_reason"),
                "human_review_required": True,
            }
            line = {**item, "frozen_review_text": frozen}
            handle.write(json.dumps(line, ensure_ascii=False) + "\n")
            manifest_items.append(item)
    manifest = {
        "schema_version": "pertinence_authorized_private_manifest_v1",
        "wave": wave,
        "stamp": stamp,
        "count": len(manifest_items),
        "instrument_path": str(instrument_path),
        "items_sha256": hashlib.sha256(
            json.dumps(manifest_items, sort_keys=True, ensure_ascii=False).encode()
        ).hexdigest(),
        "id_set_sha256": hashlib.sha256(
            "|".join(sorted(str(i["document_id"]) for i in manifest_items if i.get("document_id"))).encode()
        ).hexdigest(),
    }
    manifest_path = root / f"pertinence_instrument_manifest_{wave.lower()}_{stamp}.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    manifest["manifest_path"] = str(manifest_path)
    return manifest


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