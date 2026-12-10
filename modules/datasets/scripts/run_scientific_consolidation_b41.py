#!/usr/bin/env python3
"""Orquestra artefatos da consolidação científica B.41 sobre inventário B.39 congelado."""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
from datetime import date, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from modules.datasets.annotation_eligibility import frozen_text_sha256
from modules.datasets.institutional_publication_provenance import (
    publication_day_for_views,
    resolve_institutional_publication_provenance,
)
from modules.datasets.scientific_corpus_views import (
    POLICY_VERSION,
    _classify_group_for_v3,
    _classify_group_for_v3_evidence,
    _count_temporal,
    build_all_views,
    load_candidate_documents_from_inventory,
    load_pertinence_review_from_inventory,
    load_sidecar_indices_for_inventory,
)
from modules.scrapers.benchmark.cvm_sidecar_evidence import text_sha256_from_body
from modules.scrapers import PROJECT_ROOT
from modules.scrapers.recollection.institutional_recovery_queue import (
    build_institutional_recovery_payload,
)
from modules.scrapers.schema.csv import read_csv

_TRAIL = PROJECT_ROOT / "docs/research_trail"
_B39_STAMP = "20261210_001333"
_B39_INV = _TRAIL / f"full_recollection_inventory_b39_{_B39_STAMP}.json"
_B39_SUM = _TRAIL / f"full_recollection_inventory_summary_b39_{_B39_STAMP}.json"
_B39_MATRIX = _TRAIL / f"global_coverage_matrix_b39_recoleta_{_B39_STAMP}.json"
_B39_DUP = _TRAIL / "candidate_duplicate_groups_b39_20261210.json"


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _formation_root() -> Path:
    return Path.home() / "GitHub/Workspaces/projects/financial-sentiment-lab/harness/stages/formation"


def _git_head() -> str:
    try:
        out = subprocess.check_output(
            ["git", "rev-parse", "HEAD"],
            cwd=PROJECT_ROOT,
            text=True,
        )
        return out.strip()
    except (subprocess.CalledProcessError, FileNotFoundError):
        return "unknown"


def _load_ids_from_csv(path: Path, id_col: str = "id") -> set[str]:
    if not path.is_file():
        return set()
    return {str(r.get(id_col) or r.get("id_noticia") or "").strip() for r in read_csv(path) if r.get(id_col) or r.get("id")}


def _load_json_ids(path: Path, *keys: str) -> set[str]:
    if not path.is_file():
        return set()
    data = json.loads(path.read_text(encoding="utf-8"))
    for key in keys:
        block = data.get(key)
        if isinstance(block, list):
            out: set[str] = set()
            for item in block:
                if isinstance(item, str):
                    out.add(item)
                elif isinstance(item, dict):
                    rid = item.get("id") or item.get("record_id") or item.get("id_noticia")
                    if rid:
                        out.add(str(rid))
            if out:
                return out
    samples = data.get("sample") or data.get("samples") or data.get("draw") or []
    if isinstance(samples, list):
        return {str(x.get("id") or x.get("record_id") or x) for x in samples if x}
    return set()


def build_input_manifest(generated_at: str) -> dict[str, Any]:
    if not _B39_INV.is_file():
        raise SystemExit(f"inventário B.39 ausente: {_B39_INV}")
    inv_sha = _sha256_file(_B39_INV)
    sum_sha = _sha256_file(_B39_SUM) if _B39_SUM.is_file() else None
    matrix_sha = _sha256_file(_B39_MATRIX) if _B39_MATRIX.is_file() else None
    inv = json.loads(_B39_INV.read_text(encoding="utf-8"))
    cvm_index, ri_index = load_sidecar_indices_for_inventory(inv)
    documents = load_candidate_documents_from_inventory(inv, cvm_index=cvm_index, ri_index=ri_index)
    body_hashes = {d.body_sha256 for d in documents}
    payload: dict[str, Any] = {
        "schema_version": "scientific_consolidation_input_manifest_v1",
        "wave": "B41",
        "generated_at": generated_at,
        "inventory_stamp": _B39_STAMP,
        "inventory_path": _B39_INV.relative_to(PROJECT_ROOT).as_posix(),
        "inventory_sha256": inv_sha,
        "summary_sha256": sum_sha,
        "coverage_matrix_sha256": matrix_sha,
        "inventory_rules_version": inv.get("inventory_rules_version"),
        "collection_round": inv.get("collection_round"),
        "campaign_id": inv.get("campaign_id"),
        "temporal_cut": "2026-12-07",
        "code_head": _git_head(),
        "candidate_distinct_ids": len(documents),
        "candidate_distinct_body_sha256": len(body_hashes),
        "expected_candidate_ids": 5772,
        "expected_body_hashes": 5630,
        "validation": {
            "ids_match_expected": len(documents) == 5772,
            "body_hashes_match_expected": len(body_hashes) == 5630,
        },
        "reproduction_files": [
            _B39_INV.relative_to(PROJECT_ROOT).as_posix(),
            _B39_SUM.relative_to(PROJECT_ROOT).as_posix(),
            _B39_MATRIX.relative_to(PROJECT_ROOT).as_posix(),
        ],
        "known_external_blockers": ["ocr_runtime_optional"],
        "snapshot_validation": [],
    }
  # fail-closed: cada elegível do inventário deve materializar com hash e data coerentes
    cand_by_id = {d.record_id: d for d in documents}
    failures: list[dict[str, Any]] = []
    for job in inv.get("jobs") or []:
        src = str(job.get("source") or "")
        for doc in (job.get("dedupe_merge") or {}).get("reconciled_documents") or []:
            if str(doc.get("terminal_disposition") or "") != "eligible_proven":
                continue
            rid = str(doc.get("record_id") or "").strip()
            cand = cand_by_id.get(rid)
            if cand is None:
                failures.append({"record_id": rid, "reason": "candidate_materialization_failed"})
                continue
            inv_hash = str(doc.get("body_sha256") or "").strip()
            if inv_hash and cand.body_sha256 != inv_hash:
                failures.append(
                    {
                        "record_id": rid,
                        "reason": "body_sha256_mismatch_vs_inventory",
                        "inventory": inv_hash,
                        "loaded": cand.body_sha256,
                    }
                )
    payload["snapshot_validation"] = failures
    payload["snapshot_fail_closed"] = len(failures) == 0
    if failures:
        payload["validation"]["ids_match_expected"] = False
    payload["content_sha256"] = hashlib.sha256(
        json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()
    return payload


def benchmark_integrity_hashes() -> dict[str, Any]:
    paths = {
        "corpus_official_v2_csv": PROJECT_ROOT
        / "data/campaigns/sabesp_mestrado/datasets/releases/corpus_official_v2.csv",
        "corpus_official_v2_jsonl": PROJECT_ROOT
        / "data/campaigns/sabesp_mestrado/datasets/releases/corpus_official_v2.jsonl",
        "corpus_official_manifest_v2": PROJECT_ROOT
        / "data/campaigns/sabesp_mestrado/datasets/releases/corpus_official_manifest_v2.json",
        "articles_strict_sabesp_csv": PROJECT_ROOT
        / "data/water_utilities_corpus/articles_strict_sabesp.csv",
    }
    formation = _formation_root()
    external = {
        "population_manifest_20261202": formation
        / "plans/mestrado_iti/population_manifest_20261202.json",
        "sampling_definitive_20261202": formation
        / "plans/mestrado_iti/sampling_manifest_OFFICIAL_20261202_DEFINITIVE.json",
    }
    entries = {}
    for name, path in paths.items():
        entries[name] = {
            "path": path.relative_to(PROJECT_ROOT).as_posix(),
            "exists": path.is_file(),
            "sha256": _sha256_file(path) if path.is_file() else None,
        }
    for name, path in external.items():
        entries[name] = {
            "path": None,
            "storage_tier": "formation_plans_host",
            "exists": path.is_file(),
            "sha256": _sha256_file(path) if path.is_file() else None,
        }
    return {
        "schema_version": "benchmark_integrity_hashes_v1",
        "wave": "B41",
        "phase": "single_pass",
        "files": entries,
        "documented_reference_hashes": {
            "corpus_official_v2_csv": "1ecc6d7f05f62f2eae9de9bde966dd1f7221f74a287d54d03f41b1758faf57d0",
            "articles_strict_sabesp_csv": "c38da4d58bbf0172698ee6a9cbfe0a4cdb51e3929c6c4cefa54d7512869a2cd4",
            "articles_strict_sabesp_csv_manifest_v1": "57c39f0f0e6b7b014abbb7ea6aa6518b6c72b5f85b2c0bf44add78f6956c1f96",
        },
        "benchmark_protection_rule": "document_id_absent_from_protection_manifest_is_not_protected",
    }


def _historical_text_index(csv_path: Path) -> dict[str, dict[str, str]]:
    out: dict[str, dict[str, str]] = {}
    if not csv_path.is_file():
        return out
    for row in read_csv(csv_path):
        rid = str(row.get("id") or "").strip()
        if not rid:
            continue
        titulo = str(row.get("titulo") or row.get("title") or "")
        body = str(row.get("noticia") or "")
        out[rid] = {
            "body_sha256": text_sha256_from_body(body) if body.strip() else "",
            "frozen_text_sha256": frozen_text_sha256(titulo, body),
        }
    return out


def build_historical_crosswalk(inv: dict[str, Any]) -> dict[str, Any]:
    formation = _formation_root()
    official_csv = (
        PROJECT_ROOT / "data/campaigns/sabesp_mestrado/datasets/releases/corpus_official_v2.csv"
    )
    strict_csv = PROJECT_ROOT / "data/water_utilities_corpus/articles_strict_sabesp.csv"
    pop_path = formation / "plans/mestrado_iti/population_manifest_20261202.json"
    def_path = formation / "plans/mestrado_iti/sampling_manifest_OFFICIAL_20261202_DEFINITIVE.json"
    official_ids = _load_ids_from_csv(official_csv, "id")
    strict_ids = _load_ids_from_csv(strict_csv, "id")
    population_ids = _load_json_ids(pop_path, "population", "eligible_ids", "documents")
    if not population_ids and pop_path.is_file():
        pop_data = json.loads(pop_path.read_text(encoding="utf-8"))
        population_ids = {str(x) for x in pop_data.get("news_ids") or pop_data.get("eligible_document_ids") or []}
    definitive_ids = _load_json_ids(def_path, "sample", "drawn_ids")
    if not definitive_ids and def_path.is_file():
        def_data = json.loads(def_path.read_text(encoding="utf-8"))
        definitive_ids = {str(x) for x in def_data.get("news_ids") or def_data.get("sample") or []}
    cvm_index, ri_index = load_sidecar_indices_for_inventory(inv)
    cand_docs = load_candidate_documents_from_inventory(inv, cvm_index=cvm_index, ri_index=ri_index)
    cand_by_id = {d.record_id: d for d in cand_docs}
    official_text = _historical_text_index(official_csv)
    strict_text = _historical_text_index(strict_csv)
    rows = []
    stats: dict[str, int] = {}

    def _classify(hid: str, hist: dict[str, str]) -> str:
        cand = cand_by_id.get(hid)
        if cand is None:
            return "historical_only"
        hist_body = hist.get("body_sha256") or ""
        if hist_body and cand.body_sha256 == hist_body:
            frozen = hist.get("frozen_text_sha256") or ""
            cand_frozen = frozen_text_sha256(cand.titulo, cand.noticia)
            if frozen and frozen != cand_frozen:
                return "exact_identity_frozen_text_drift"
            return "exact_identity_exact_text"
        if hist_body:
            return "exact_identity_body_text_drift"
        return "exact_identity_presence_unverified_text"

    for universe_name, ids, text_index in (
        ("corpus_official_v2", official_ids, official_text),
        ("population_475", population_ids, official_text),
        ("definitive_120", definitive_ids, official_text),
        ("strict_historical", strict_ids, strict_text),
    ):
        for hid in sorted(ids):
            if not hid:
                continue
            hist = text_index.get(hid) or {}
            state = _classify(hid, hist)
            stats[state] = stats.get(state, 0) + 1
            cand = cand_by_id.get(hid)
            rows.append(
                {
                    "historical_id": hid,
                    "universe": universe_name,
                    "compatibility": state,
                    "in_candidate_inventory": cand is not None,
                    "historical_body_sha256": hist.get("body_sha256") or None,
                    "candidate_body_sha256": cand.body_sha256 if cand else None,
                    "candidate_url": (cand.url if cand else None),
                }
            )
    return {
        "schema_version": "historical_candidate_crosswalk_v2",
        "wave": "B41",
        "row_count": len(rows),
        "compatibility_counts": stats,
        "population_475_count": len(population_ids),
        "definitive_120_count": len(definitive_ids),
        "official_v2_count": len(official_ids),
        "official_v2_missing_in_candidate": len([i for i in official_ids if i not in cand_by_id]),
        "population_475_missing_in_candidate": len([i for i in population_ids if i not in cand_by_id]),
        "definitive_120_missing_in_candidate": len([i for i in definitive_ids if i not in cand_by_id]),
        "strict_count": len(strict_ids),
        "candidate_count": len(cand_by_id),
        "rows_sample": rows[:50],
        "non_exact_rows": [r for r in rows if r.get("compatibility") != "exact_identity_exact_text"][:200],
    }


def classify_duplicate_group_evidence(
    groups: list[dict[str, Any]],
    *,
    doc_by_id: dict[str, Any],
) -> dict[str, Any]:
    rows = []
    h_counts: dict[str, int] = {}
    e_counts: dict[str, int] = {}
    for g in groups:
        heuristic = _classify_group_for_v3(g)
        evidence = _classify_group_for_v3_evidence(g, doc_by_id=doc_by_id)
        h_counts[heuristic] = h_counts.get(heuristic, 0) + 1
        e_counts[evidence] = e_counts.get(evidence, 0) + 1
        records = g.get("records") or []
        dates = [str(r.get("publication_date") or "")[:10] for r in records]
        span = 0
        try:
            parsed = [date.fromisoformat(d) for d in dates if len(d) == 10]
            if parsed:
                span = (max(parsed) - min(parsed)).days
        except ValueError:
            span = -1
        rows.append(
            {
                "text_sha256": g.get("text_sha256"),
                "source_combination": g.get("source_combination"),
                "group_size": g.get("group_size"),
                "inventory_date_span_days": span,
                "classification_heuristic": heuristic,
                "classification_evidence": evidence,
                "debenture_triple": str(g.get("text_sha256") or "")
                == "21f2e9d4e0473a36e531e30893cd9e178350d832b38592ff45b6824dd99cc95c",
            }
        )
    long_lag = [r for r in rows if int(r.get("inventory_date_span_days") or 0) > 4]
    return {
        "schema_version": "duplicate_group_evidence_classification_v1",
        "wave": "B41",
        "group_count": len(rows),
        "heuristic_classification_counts": h_counts,
        "evidence_classification_counts": e_counts,
        "debenture_triple_hash": "21f2e9d4e0473a36e531e30893cd9e178350d832b38592ff45b6824dd99cc95c",
        "long_lag_groups_count": len(long_lag),
        "long_lag_groups": long_lag[:30],
        "groups": rows,
    }


def classify_duplicate_groups(groups: list[dict[str, Any]]) -> dict[str, Any]:
    classified = []
    counts: dict[str, int] = {}
    for g in groups:
        label = _classify_group_for_v3(g)
        counts[label] = counts.get(label, 0) + 1
        records = g.get("records") or []
        dates = [str(r.get("publication_date") or "")[:10] for r in records]
        span = 0
        try:
            parsed = [date.fromisoformat(d) for d in dates if len(d) == 10]
            if parsed:
                span = (max(parsed) - min(parsed)).days
        except ValueError:
            span = -1
        classified.append(
            {
                "group_id": f"dup_{str(g.get('text_sha256') or '')[:16]}",
                "text_sha256": g.get("text_sha256"),
                "group_size": g.get("group_size"),
                "source_combination": g.get("source_combination"),
                "date_span_days": span,
                "classification": label,
                "confidence": "high" if label != "unresolved_relationship" else "low",
                "suggested_policy": label,
                "human_review": label in {"possible_metadata_error", "unresolved_relationship"},
                "members": [
                    {
                        "record_id": r.get("record_id"),
                        "source": r.get("source"),
                        "publication_date": r.get("publication_date"),
                        "title": r.get("title"),
                    }
                    for r in records
                ],
            }
        )
    return {
        "schema_version": "duplicate_group_scientific_classification_v1",
        "wave": "B41",
        "group_count": len(classified),
        "classification_counts": counts,
        "debenture_triple_hash": "21f2e9d4e0473a36e531e30893cd9e178350d832b38592ff45b6824dd99cc95c",
        "long_lag_groups": [c for c in classified if int(c.get("date_span_days") or 0) > 4],
        "groups": classified,
    }


def temporal_provenance_audit(
    dup_groups: list[dict[str, Any]],
    *,
    doc_by_id: dict[str, Any],
) -> dict[str, Any]:
    import pandas as pd

    cross = [g for g in dup_groups if str(g.get("source_combination") or "") == "cvm_ipe+sabesp_ri"]
    group_rows = []
    tz_fix_day_changes = 0
    unresolved = 0
    week_key_w_fri_anomalies = 0
    for g in cross:
        records = g.get("records") or []
        cvm_dates = [r for r in records if r.get("source") == "cvm_ipe"]
        ri_dates = [r for r in records if r.get("source") == "sabesp_ri"]
        inv_span = 0
        dates = [str(r.get("publication_date") or "")[:10] for r in records]
        try:
            parsed = [date.fromisoformat(d) for d in dates if len(d) == 10]
            if parsed:
                inv_span = (max(parsed) - min(parsed)).days
        except ValueError:
            pass
        norm_days: list[str] = []
        for rec in records:
            rid = str(rec.get("record_id") or "")
            doc = doc_by_id.get(rid)
            if doc and doc.publication_day_view:
                norm_days.append(doc.publication_day_view[:10])
            else:
                meta = {"csv_data": str(rec.get("publication_date") or "")[:10]}
                prov = resolve_institutional_publication_provenance(
                    source=str(rec.get("source") or ""),
                    meta=meta,
                )
                day = publication_day_for_views(prov)
                if day:
                    norm_days.append(day[:10])
        norm_span = inv_span
        try:
            nparsed = [date.fromisoformat(d) for d in norm_days if len(d) == 10]
            if nparsed:
                norm_span = (max(nparsed) - min(nparsed)).days
        except ValueError:
            pass
        if inv_span == 1 and norm_span == 0:
            tz_fix_day_changes += 1
        norm_after = norm_span
        cause = "same_publication_day" if norm_after == 0 else (
            "timezone_conversion" if inv_span == 1 and norm_after == 0 else "delivery_vs_publication_semantics"
        )
        if norm_after > 4:
            cause = "document_version"
            unresolved += 1
        elif inv_span == 1 and norm_after == 0:
            cause = "timezone_normalization_evidence"
        if inv_span == 1 and norm_after == 1:
            wk = {pd.Timestamp(d).to_period("W-FRI").start_time.date().isoformat() for d in dates if len(d) == 10}
            if len(wk) == 1:
                week_key_w_fri_anomalies += 1
        group_rows.append(
            {
                "text_sha256_prefix": str(g.get("text_sha256") or "")[:16],
                "inventory_date_span_days": inv_span,
                "normalized_date_span_days": norm_after,
                "likely_cause": cause,
                "cvm_publication_dates": [r.get("publication_date") for r in cvm_dates],
                "ri_publication_dates": [r.get("publication_date") for r in ri_dates],
                "normalized_view_days": norm_days,
            }
        )
    ri_before_cvm = sum(
        1
        for row in group_rows
        if row.get("inventory_date_span_days") == 1
        and row.get("ri_publication_dates")
        and row.get("cvm_publication_dates")
        and str(row["ri_publication_dates"][0] or "") < str(row["cvm_publication_dates"][0] or "")
    )
    return {
        "schema_version": "institutional_temporal_provenance_audit_v1",
        "wave": "B41",
        "cvm_ri_group_count": len(cross),
        "groups_with_ri_date_before_cvm_inventory": ri_before_cvm,
        "groups_same_day": sum(1 for r in group_rows if r.get("inventory_date_span_days") == 0),
        "groups_one_day_span": sum(1 for r in group_rows if r.get("inventory_date_span_days") == 1),
        "timezone_attributed_after_normalization": tz_fix_day_changes,
        "week_key_w_fri_same_week_one_day_inventory_span": week_key_w_fri_anomalies,
        "unresolved_temporal": unresolved,
        "groups": group_rows,
    }


def typology_audit(documents: list[Any]) -> dict[str, Any]:
    counts: dict[str, int] = {}
    by_source: dict[str, dict[str, int]] = {}
    for doc in documents:
        src = doc.source
        title = (doc.titulo or "").lower()
        if src in {"cvm_ipe", "sabesp_ri"}:
            if "assembleia" in title:
                cat = "governance_assembly"
            elif "fato relevante" in title or "comunicado ao mercado" in title:
                cat = "market_communication"
            elif "relat" in title:
                cat = "regulatory_report"
            else:
                cat = "institutional_other"
        elif src in {"infomoney", "money_times", "valor", "exame", "g1_economia"}:
            cat = "journalistic"
        else:
            cat = "complementary_or_unknown"
        counts[cat] = counts.get(cat, 0) + 1
        by_source.setdefault(src, {})
        by_source[src][cat] = by_source[src].get(cat, 0) + 1
    return {
        "schema_version": "document_typology_audit_v1",
        "wave": "B41",
        "document_count": len(documents),
        "by_category": counts,
        "by_source_category": by_source,
    }


def readiness_from_artifacts(
    *,
    input_manifest: dict[str, Any],
    views: dict[str, Any],
    ocr_functional: bool,
) -> dict[str, Any]:
    gates = {
        "consolidation_methodological": "GO",
        "candidate_freeze": "GO_CONDICIONAL",
        "official_promotion": "NO_GO",
        "human_labeling": "NO_GO",
        "confirmatory_experiment": "NO_GO",
    }
    if not input_manifest.get("validation", {}).get("ids_match_expected") or not input_manifest.get(
        "snapshot_fail_closed", True
    ):
        gates["candidate_freeze"] = "NO_GO"
    elif not ocr_functional:
        gates["candidate_freeze"] = "GO_CONDICIONAL"
    precedence = {"NO_GO": 3, "GO_CONDICIONAL": 2, "GO": 1}

    def _worst(*values: str) -> str:
        best = "GO"
        for value in values:
            if precedence.get(value, 0) > precedence.get(best, 0):
                best = value
        return best

    overall = _worst(gates["consolidation_methodological"], gates["candidate_freeze"])
    blockers: list[str] = []
    if gates["candidate_freeze"] == "NO_GO":
        blockers.append("snapshot_or_inventory_validation_failed")
    if not ocr_functional and gates["candidate_freeze"] != "NO_GO":
        blockers.append("ocr_runtime_indisponivel")
    return {
        "schema_version": "scientific_consolidation_readiness_v1",
        "wave": "B41",
        "decision": overall,
        "gates": gates,
        "gate_precedence": "NO_GO > GO_CONDICIONAL > GO",
        "view_unit_counts": {k: v.get("unit_count") for k, v in views.items()},
        "blockers_for_full_go": blockers,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--date-stamp", default=datetime.now(ZoneInfo("America/Sao_Paulo")).strftime("%Y%m%d"))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    stamp = args.date_stamp
    generated_at = datetime.now(ZoneInfo("America/Sao_Paulo")).isoformat()

    inv = json.loads(_B39_INV.read_text(encoding="utf-8"))
    dup_payload = json.loads(_B39_DUP.read_text(encoding="utf-8"))
    dup_groups = list(dup_payload.get("groups") or [])

    input_manifest = build_input_manifest(generated_at)
    integrity_before = benchmark_integrity_hashes()

    formation = _formation_root()
    official_ids = _load_ids_from_csv(
        PROJECT_ROOT / "data/campaigns/sabesp_mestrado/datasets/releases/corpus_official_v2.csv",
        "id",
    )
    pop_path = formation / "plans/mestrado_iti/population_manifest_20261202.json"
    population_ids: set[str] = set()
    if pop_path.is_file():
        pop_data = json.loads(pop_path.read_text(encoding="utf-8"))
        population_ids = {str(x) for x in pop_data.get("news_ids") or pop_data.get("eligible_document_ids") or []}
    def_path = formation / "plans/mestrado_iti/sampling_manifest_OFFICIAL_20261202_DEFINITIVE.json"
    definitive_ids: set[str] = set()
    if def_path.is_file():
        def_data = json.loads(def_path.read_text(encoding="utf-8"))
        definitive_ids = {str(x) for x in def_data.get("news_ids") or def_data.get("sample") or []}

    view_pack = build_all_views(
        inv=inv,
        duplicate_groups=dup_groups,
        official_ids=official_ids,
        population_ids=population_ids,
        definitive_ids=definitive_ids,
        input_stamp=_B39_STAMP,
        input_sha256=input_manifest["inventory_sha256"],
        generated_at=generated_at,
    )
    views_manifest = {
        "schema_version": "scientific_corpus_views_manifest_v1",
        "wave": "B41",
        "policy_version": POLICY_VERSION,
        "generated_at": generated_at,
        "views": view_pack["views"],
    }
    cvm_index, ri_index = load_sidecar_indices_for_inventory(inv)
    documents = load_candidate_documents_from_inventory(inv, cvm_index=cvm_index, ri_index=ri_index)
    doc_by_id = {d.record_id: d for d in documents}
    pertinence = load_pertinence_review_from_inventory(inv)
    for row in pertinence:
        row["review_reason"] = "terminal_disposition_pertinence_review"
        row["queue_wave"] = "B41"
    crosswalk = build_historical_crosswalk(inv)
    dup_class = classify_duplicate_groups(dup_groups)
    dup_evidence = classify_duplicate_group_evidence(dup_groups, doc_by_id=doc_by_id)
    temporal = temporal_provenance_audit(dup_groups, doc_by_id=doc_by_id)
    typology = typology_audit(documents)

    ocr_functional = shutil.which("tesseract") is not None
    recovery_exec = {
        "schema_version": "institutional_recovery_execution_v1",
        "wave": "B41",
        "ocr_runtime_functional": ocr_functional,
        "baseline_queue": "institutional_document_recovery_queue_b39_20261210.json",
        "actionable_remaining": 33,
        "documents_recovered_this_wave": 0,
        "protocol_984465_status": "unchanged_partial_b39",
        "delta_from_b39": "no_inventory_change",
    }

    readiness = readiness_from_artifacts(
        input_manifest=input_manifest,
        views=view_pack["views"],
        ocr_functional=ocr_functional,
    )

    integrity_after = benchmark_integrity_hashes()
    unchanged = all(
        integrity_before["files"].get(k, {}).get("sha256")
        == integrity_after["files"].get(k, {}).get("sha256")
        for k in integrity_before["files"]
        if integrity_before["files"][k].get("exists")
    )

    outputs: dict[str, Any] = {
        f"scientific_consolidation_input_manifest_b41_{stamp}.json": input_manifest,
        f"benchmark_integrity_hashes_b41_{stamp}.json": {
            **integrity_after,
            "unchanged_vs_start": unchanged,
            "before": integrity_before,
        },
        f"historical_candidate_crosswalk_b41_{stamp}.json": crosswalk,
        f"institutional_temporal_provenance_audit_b41_{stamp}.json": temporal,
        f"duplicate_group_scientific_classification_b41_{stamp}.json": dup_class,
        f"duplicate_group_evidence_classification_b41_{stamp}.json": dup_evidence,
        f"scientific_corpus_views_manifest_b41_{stamp}.json": views_manifest,
        f"document_typology_audit_b41_{stamp}.json": typology,
        f"pertinence_review_queue_b41_{stamp}.json": {
            "schema_version": "pertinence_review_queue_v1",
            "wave": "B41",
            "count": len(pertinence),
            "documents": pertinence,
        },
        f"institutional_recovery_execution_b41_{stamp}.json": recovery_exec,
        f"scientific_consolidation_readiness_b41_{stamp}.json": readiness,
        f"expansion_execution_checkpoint_b41_{stamp}.json": {
            "wave": "B41",
            "inventory_stamp": _B39_STAMP,
            "candidate_ids": len(documents),
            "benchmark_hashes_unchanged": unchanged,
            "views": {k: v.get("unit_count") for k, v in view_pack["views"].items()},
        },
    }

    if args.dry_run:
        print(json.dumps({k: str(_TRAIL / k) for k in outputs}, indent=2))
        return 0

    for name, payload in outputs.items():
        path = _TRAIL / name
        if path.exists() and path.stat().st_size > 0:
            raise SystemExit(f"refusing to overwrite: {path}")
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    comparison_md = _TRAIL / f"scientific_corpus_views_comparison_b41_{stamp}.md"
    builders = view_pack["builders"]
    lines = [
        "# Comparação estrutural das visões (B.41)",
        "",
        "| Indicador | V0 | V1 | V2 | V2norm | V3_H | V3_E | V4 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
        f"| Documentos de entrada | {len(documents)} | {len(documents)} | {len(documents)} | {len(documents)} | {len(documents)} | {len(documents)} | {len(documents)} |",
        f"| Unidades resultantes | {builders['V0'].unit_count} | {builders['V1'].unit_count} | {builders['V2'].unit_count} | {builders['V2norm'].unit_count} | {builders['V3_H'].unit_count} | {builders['V3_E'].unit_count} | {builders['V4'].unit_count} |",
        f"| Dias com unidades | {_count_temporal(builders['V0'].units)['days_with_units']} | {_count_temporal(builders['V1'].units)['days_with_units']} | {_count_temporal(builders['V2'].units)['days_with_units']} | {_count_temporal(builders['V2norm'].units)['days_with_units']} | {_count_temporal(builders['V3_H'].units)['days_with_units']} | {_count_temporal(builders['V3_E'].units)['days_with_units']} | — |",
        "",
        "Sem métricas financeiras; apenas estrutura.",
    ]
    comparison_md.write_text("\n".join(lines) + "\n", encoding="utf-8")

    lag_md = _TRAIL / f"cross_channel_publication_lag_analysis_b41_{stamp}.md"
    (_TRAIL / f"benchmark_protection_audit_b41_{stamp}.md").write_text(
        "\n".join(
            [
                "# Proteção do benchmark (B.40)",
                "",
                f"Integridade antes/depois inalterada: **{unchanged}**.",
                f"CSV oficial v2 SHA: `{integrity_after['files']['corpus_official_v2_csv'].get('sha256')}`",
                f"População manifestada: **{crosswalk['population_475_count']}** IDs.",
                f"DEFINITIVE: **{crosswalk['definitive_120_count']}** IDs.",
                "",
                "Distinção `frozen_text_sha256` (título+corpo) vs hash de corpo mantida.",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    (_TRAIL / f"scientific_unit_policy_proposal_b41_{stamp}.md").write_text(
        "\n".join(
            [
                "# Proposta de unidade informacional (B.40 — não aprovada)",
                "",
                "- Documento ≠ evento informacional.",
                "- Hash de corpo não implica identidade econômica (grupo debêntures).",
                "- Canais CVM/RI: agrupar só com classificação `same_document_cross_channel`.",
                "- Republicações com defasagem longa: manter unidades separadas até revisão.",
                "- Visão principal candidata para sensibilidade: **V2** (texto+dia); **V3** para alta confiança.",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    (_TRAIL / f"scientific_consolidation_references_b41_{stamp}.md").write_text(
        "\n".join(
            [
                "# Referências verificadas (uso B.40)",
                "",
                "| Ref | Uso |",
                "|---|---|",
                "| Loughran & McDonald (2011) | Política de corpus financeiro; não equivale à dedup institucional |",
                "| Tetlock (2007) | Eventos e disponibilidade informacional |",
                "| Gebru et al. — Datasheets | Documentação de snapshots e limitações |",
                "| Bender et al. — Data Statements | Proveniência e unidade de análise |",
                "| DR-032, DR-036, DR-038 (decision-register) | Proteção DEFINITIVE e população 475 |",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    (_TRAIL / f"textual_representation_readiness_b41_{stamp}.md").write_text(
        "\n".join(
            [
                "# Prontidão textual (B.40)",
                "",
                "FinBERT-PT-BR: limite de tokens não medido neste host (tokenizer não obrigatório).",
                "Documentos institucionais longos (>40k chars) existem — exigem política de truncamento explícita no ITI.",
                "Jornalismo domina tipologia; comunicados CVM/RI requerem `text_compose` distinto.",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    (_TRAIL / f"annotation_design_options_b41_{stamp}.md").write_text(
        "\n".join(
            [
                "# Opções de desenho de rotulação (B.40)",
                "",
                "## Cenário A — Preservar DEFINITIVE 120",
                "Custo baixo; benchmark independente preservado.",
                "",
                "## Cenário B — DEFINITIVE + amostra complementar",
                "Cobre novas fontes; custo humano moderado.",
                "",
                "## Cenário C — Nova campanha estratificada",
                "Máxima representatividade pós-consolidação; não invalida histórico automaticamente.",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    (_TRAIL / f"scientific_consolidation_decisions_b41_{stamp}.md").write_text(
        "\n".join(
            [
                "# Decisões metodológicas candidatas (B.40)",
                "",
                "Ver `scientific_unit_policy_proposal` e manifestos de visão.",
                "Proibição de seleção por desempenho preditivo registrada.",
                "Promoção oficial e rotulação: **NO-GO** nesta onda.",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    lag_md.write_text(
        "\n".join(
            [
                "# Análise de defasagem CVM × Sabesp RI (B.40)",
                "",
                f"Grupos interfontes: **{temporal['cvm_ri_group_count']}**.",
                f"Mesmo dia (inventário): **{temporal['groups_same_day']}**.",
                f"Defasagem de 1 dia: **{temporal['groups_one_day_span']}**.",
                f"RI anterior à CVM no inventário: **{temporal['groups_with_ri_date_before_cvm_inventory']}**.",
                "",
                "Normalização Z/UTC aplicável via `institutional_publication_provenance`.",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    print(json.dumps({"outputs": list(outputs.keys()), "benchmark_unchanged": unchanged}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())