#!/usr/bin/env python3
"""Consolidação científica B.42 — ledger, V3-E, crosswalk/V4, gates G1–G6."""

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
from modules.datasets.candidate_freeze_readiness import evaluate_freeze_readiness
from modules.datasets.scientific_candidate_ledger import (
    build_scientific_candidate_ledger,
    snapshot_validation_from_ledger,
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
from modules.datasets.scientific_evidence_v3e import (
    DEBENTURE_TRIPLE_HASH,
    classify_group_v3_evidence,
    evidence_level_for_group,
)
from modules.datasets.scripts.run_scientific_consolidation_b41 import (
    _B39_DUP,
    _B39_INV,
    _B39_MATRIX,
    _B39_STAMP,
    _B39_SUM,
    _formation_root,
    _git_head,
    _historical_text_index,
    _load_ids_from_csv,
    _load_json_ids,
    _sha256_file,
    benchmark_integrity_hashes,
    classify_duplicate_groups,
    temporal_provenance_audit,
    typology_audit,
)
from modules.scrapers import PROJECT_ROOT

_TRAIL = PROJECT_ROOT / "docs/research_trail"
_TZ = ZoneInfo("America/Sao_Paulo")


def _stamp_now() -> str:
    return datetime.now(_TZ).strftime("%Y%m%d_%H%M%S")


def build_input_manifest(
    generated_at: str,
    *,
    ledger: dict[str, Any],
) -> dict[str, Any]:
    if not _B39_INV.is_file():
        raise SystemExit(f"inventário B.39 ausente: {_B39_INV}")
    inv_sha = _sha256_file(_B39_INV)
    sum_sha = _sha256_file(_B39_SUM) if _B39_SUM.is_file() else None
    matrix_sha = _sha256_file(_B39_MATRIX) if _B39_MATRIX.is_file() else None
    inv = json.loads(_B39_INV.read_text(encoding="utf-8"))
    failures = snapshot_validation_from_ledger(ledger)
    body_hashes = {
        r.get("computed_body_sha256")
        for r in ledger.get("rows") or []
        if r.get("computed_body_sha256")
    }
    payload: dict[str, Any] = {
        "schema_version": "scientific_consolidation_input_manifest_v2",
        "wave": "B42",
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
        "candidate_distinct_ids": ledger.get("row_count"),
        "candidate_distinct_body_sha256": len(body_hashes),
        "expected_candidate_ids": 5772,
        "expected_body_hashes": 5630,
        "ledger_hash_verification_counts": ledger.get("hash_verification_counts"),
        "verified_or_first_time_count": ledger.get("verified_or_first_time_count"),
        "historical_hash_unavailable_count": ledger.get("historical_hash_unavailable_count"),
        "validation": {
            "ids_match_expected": ledger.get("row_count") == 5772,
            "body_hashes_match_expected": len(body_hashes) == 5630,
        },
        "snapshot_validation": failures,
        "snapshot_fail_closed": len(failures) == 0 and ledger.get("fail_closed", False),
        "known_external_blockers": ["ocr_runtime_optional"],
    }
    if failures or not ledger.get("fail_closed"):
        payload["validation"]["ids_match_expected"] = False
    payload["content_sha256"] = hashlib.sha256(
        json.dumps({k: v for k, v in payload.items() if k != "content_sha256"}, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()
    return payload


def _crosswalk_state(hid: str, cand: Any | None, hist: dict[str, str]) -> str:
    if cand is None:
        return "historical_only"
    hist_body = hist.get("body_sha256") or ""
    hist_frozen = hist.get("frozen_text_sha256") or ""
    if not hist_body and not hist_frozen:
        return "exact_identity_presence_unverified_text"
    cand_frozen = frozen_text_sha256(cand.titulo, cand.noticia)
    if hist_body and cand.body_sha256 != hist_body:
        if hist_frozen and cand_frozen == hist_frozen:
            return "same_identity_body_drift"
        return "same_identity_body_drift"
    if hist_frozen and cand_frozen != hist_frozen:
        return "same_identity_title_and_body_drift"
    if hist_frozen and cand_frozen == hist_frozen:
        return "exact_identity_exact_frozen_text"
    return "exact_identity_exact_frozen_text"


def build_historical_crosswalk(inv: dict[str, Any], *, documents: list[Any]) -> dict[str, Any]:
    formation = _formation_root()
    official_csv = PROJECT_ROOT / "data/campaigns/sabesp_mestrado/datasets/releases/corpus_official_v2.csv"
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
    cand_by_id = {d.record_id: d for d in documents}
    official_text = _historical_text_index(official_csv)
    strict_text = _historical_text_index(strict_csv)
    rows: list[dict[str, Any]] = []
    stats: dict[str, int] = {}
    per_universe: dict[str, dict[str, int]] = {}

    universes = (
        ("corpus_official_v2", official_ids, official_text),
        ("population_475", population_ids, official_text),
        ("definitive_120", definitive_ids, official_text),
        ("strict_historical", strict_ids, strict_text),
    )
    for universe_name, ids, text_index in universes:
        per_universe[universe_name] = {}
        for hid in sorted(ids):
            if not hid:
                continue
            hist = text_index.get(hid) or {}
            state = _crosswalk_state(hid, cand_by_id.get(hid), hist)
            stats[state] = stats.get(state, 0) + 1
            per_universe[universe_name][state] = per_universe[universe_name].get(state, 0) + 1
            cand = cand_by_id.get(hid)
            rows.append(
                {
                    "historical_id": hid,
                    "universe": universe_name,
                    "compatibility": state,
                    "in_candidate_inventory": cand is not None,
                    "historical_body_sha256": hist.get("body_sha256") or None,
                    "historical_frozen_text_sha256": hist.get("frozen_text_sha256") or None,
                    "candidate_body_sha256": cand.body_sha256 if cand else None,
                    "candidate_frozen_text_sha256": (
                        frozen_text_sha256(cand.titulo, cand.noticia) if cand else None
                    ),
                    "candidate_url": cand.url if cand else None,
                }
            )

    compat_by_id: dict[str, str] = {}
    for row in rows:
        hid = str(row["historical_id"])
        st = str(row["compatibility"])
        if hid not in compat_by_id or st == "historical_only":
            compat_by_id[hid] = st
        elif compat_by_id[hid] == "historical_only":
            compat_by_id[hid] = st

    return {
        "schema_version": "historical_candidate_crosswalk_v3",
        "wave": "B42",
        "row_count": len(rows),
        "compatibility_counts": stats,
        "per_universe_counts": per_universe,
        "compat_by_historical_id": compat_by_id,
        "population_475_count": len(population_ids),
        "definitive_120_count": len(definitive_ids),
        "official_v2_count": len(official_ids),
        "official_v2_missing_in_candidate": len([i for i in official_ids if i not in cand_by_id]),
        "population_475_missing_in_candidate": len([i for i in population_ids if i not in cand_by_id]),
        "definitive_120_missing_in_candidate": len([i for i in definitive_ids if i not in cand_by_id]),
        "strict_count": len(strict_ids),
        "candidate_count": len(cand_by_id),
        "rows": rows,
    }


def classify_duplicate_group_evidence(
    groups: list[dict[str, Any]],
    *,
    doc_by_id: dict[str, Any],
) -> dict[str, Any]:
    rows = []
    h_counts: dict[str, int] = {}
    e_counts: dict[str, int] = {}
    level_counts: dict[str, int] = {}
    for g in groups:
        heuristic = _classify_group_for_v3(g)
        evidence = classify_group_v3_evidence(g, doc_by_id=doc_by_id)
        level = evidence_level_for_group(g, doc_by_id=doc_by_id)
        h_counts[heuristic] = h_counts.get(heuristic, 0) + 1
        e_counts[evidence] = e_counts.get(evidence, 0) + 1
        level_counts[level] = level_counts.get(level, 0) + 1
        records = g.get("records") or []
        dates = [str(r.get("publication_date") or "")[:10] for r in records]
        span = 0
        try:
            parsed = [date.fromisoformat(d) for d in dates if len(d) == 10]
            if parsed:
                span = (max(parsed) - min(parsed)).days
        except ValueError:
            span = -1
        member_ids = [str(r.get("record_id") or "") for r in records]
        rows.append(
            {
                "group_id": f"dup_{str(g.get('text_sha256') or '')[:16]}",
                "text_sha256": g.get("text_sha256"),
                "source_combination": g.get("source_combination"),
                "group_size": g.get("group_size"),
                "member_ids": member_ids,
                "inventory_date_span_days": span,
                "classification_heuristic": heuristic,
                "classification_evidence": evidence,
                "evidence_level": level,
                "v3_h_decision": heuristic,
                "v3_e_decision": evidence,
                "debenture_triple": str(g.get("text_sha256") or "") == DEBENTURE_TRIPLE_HASH,
            }
        )
    return {
        "schema_version": "duplicate_group_evidence_classification_v2",
        "wave": "B42",
        "group_count": len(rows),
        "heuristic_classification_counts": h_counts,
        "evidence_classification_counts": e_counts,
        "evidence_level_counts": level_counts,
        "debenture_triple_hash": DEBENTURE_TRIPLE_HASH,
        "groups": rows,
    }


def build_exposure_protection_map(
    groups: list[dict[str, Any]],
    *,
    previous: dict[str, Any] | None,
) -> dict[str, Any]:
    relations: list[dict[str, Any]] = []
    for g in groups:
        sha = str(g.get("text_sha256") or "")
        member_ids = [
            str(r.get("record_id") or "").strip()
            for r in g.get("records") or []
            if str(r.get("record_id") or "").strip()
        ]
        for i, mid in enumerate(member_ids):
            for other in member_ids[i + 1 :]:
                relations.append(
                    {
                        "record_id_a": mid,
                        "record_id_b": other,
                        "relation_type": "duplicate_content_same_text_hash",
                        "text_sha256": sha,
                        "source_combination": g.get("source_combination"),
                        "protection_scope": "indirect_exposure_risk",
                    }
                )
    base = dict(previous or {})
    base.update(
        {
            "schema_version": "exposure_duplicate_protection_map_v2",
            "wave": "B42",
            "duplicate_groups": len(groups),
            "per_relation_rows": len(relations),
            "relations": relations,
        }
    )
    return base


def build_documental_baseline(
    *,
    stamp: str,
    generated_at: str,
    ledger: dict[str, Any],
    input_manifest: dict[str, Any],
    views: dict[str, Any],
) -> dict[str, Any]:
    return {
        "schema_version": "candidate_documental_baseline_v1",
        "wave": "B42",
        "stamp": stamp,
        "generated_at": generated_at,
        "inventory_stamp": _B39_STAMP,
        "policy_version": POLICY_VERSION,
        "code_head": _git_head(),
        "ledger_row_count": ledger.get("row_count"),
        "ledger_fail_closed": ledger.get("fail_closed"),
        "snapshot_fail_closed": input_manifest.get("snapshot_fail_closed"),
        "view_unit_counts": {k: v.get("unit_count") for k, v in views.items()},
        "artifact_paths": [
            f"scientific_candidate_ledger_b42_{stamp}.jsonl",
            f"scientific_corpus_views_manifest_b42_{stamp}.json",
            f"candidate_freeze_readiness_b42_{stamp}.json",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--date-stamp", default=None, help="America/Sao_Paulo stamp YYYYMMDD_HHMMSS")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    stamp = args.date_stamp or _stamp_now()
    generated_at = datetime.now(_TZ).isoformat()

    inv = json.loads(_B39_INV.read_text(encoding="utf-8"))
    dup_payload = json.loads(_B39_DUP.read_text(encoding="utf-8"))
    dup_groups = list(dup_payload.get("groups") or [])

    cvm_index, ri_index = load_sidecar_indices_for_inventory(inv)
    documents = load_candidate_documents_from_inventory(inv, cvm_index=cvm_index, ri_index=ri_index)
    doc_by_id = {d.record_id: d for d in documents}

    ledger_full = build_scientific_candidate_ledger(inv, candidates=documents)
    input_manifest = build_input_manifest(generated_at, ledger=ledger_full)
    integrity_before = benchmark_integrity_hashes()
    crosswalk = build_historical_crosswalk(inv, documents=documents)
    compat_by_id = crosswalk.get("compat_by_historical_id") or {}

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
        crosswalk_compat_by_id=compat_by_id,
    )
    views_manifest = {
        "schema_version": "scientific_corpus_views_manifest_v2",
        "wave": "B42",
        "policy_version": POLICY_VERSION,
        "generated_at": generated_at,
        "views": view_pack["views"],
    }

    pertinence = load_pertinence_review_from_inventory(inv)
    for row in pertinence:
        row.setdefault("queue_wave", "B42")

    dup_class = classify_duplicate_groups(dup_groups)
    dup_evidence = classify_duplicate_group_evidence(dup_groups, doc_by_id=doc_by_id)
    temporal = temporal_provenance_audit(dup_groups, doc_by_id=doc_by_id)
    typology = typology_audit(documents)

    ocr_functional = shutil.which("tesseract") is not None
    recovery_exec = {
        "schema_version": "institutional_recovery_execution_v2",
        "wave": "B42",
        "ocr_runtime_functional": ocr_functional,
        "protocol_984465_status": "unchanged_partial_b39",
        "documents_recovered_this_wave": 0,
    }

    integrity_after = benchmark_integrity_hashes()
    unchanged = all(
        integrity_before["files"].get(k, {}).get("sha256")
        == integrity_after["files"].get(k, {}).get("sha256")
        for k in integrity_before["files"]
        if integrity_before["files"][k].get("exists")
    )

    prev_map_path = formation / "reports/exposure_duplicate_protection_map_b41_20261211_2.json"
    prev_map = json.loads(prev_map_path.read_text(encoding="utf-8")) if prev_map_path.is_file() else None
    exposure_map = build_exposure_protection_map(dup_groups, previous=prev_map)

    readiness = evaluate_freeze_readiness(
        ledger=ledger_full,
        input_manifest=input_manifest,
        crosswalk_summary=crosswalk,
        views_manifest=views_manifest,
        duplicate_evidence=dup_evidence,
        benchmark_unchanged=unchanged,
        ocr_functional=ocr_functional,
        exposure_registry_available=False,
        exposure_duplicate_map_available=bool(exposure_map.get("relations")),
        wave="B42",
    )
    baseline = build_documental_baseline(
        stamp=stamp,
        generated_at=generated_at,
        ledger=ledger_full,
        input_manifest=input_manifest,
        views=view_pack["views"],
    )

    snapshot_validation = {
        "schema_version": "scientific_snapshot_validation_v1",
        "wave": "B42",
        "snapshot_fail_closed": input_manifest.get("snapshot_fail_closed"),
        "failure_count": len(input_manifest.get("snapshot_validation") or []),
        "failures": input_manifest.get("snapshot_validation"),
    }

    crosswalk_summary = {
        "schema_version": "historical_crosswalk_summary_v1",
        "wave": "B42",
        "row_count": crosswalk["row_count"],
        "compatibility_counts": crosswalk["compatibility_counts"],
        "per_universe_counts": crosswalk["per_universe_counts"],
        "missing_counts": {
            "official_v2": crosswalk["official_v2_missing_in_candidate"],
            "population_475": crosswalk["population_475_missing_in_candidate"],
            "definitive_120": crosswalk["definitive_120_missing_in_candidate"],
        },
    }

    outputs_l2: dict[str, Any] = {
        f"scientific_consolidation_input_manifest_b42_{stamp}.json": input_manifest,
        f"scientific_snapshot_validation_b42_{stamp}.json": snapshot_validation,
        f"benchmark_integrity_hashes_b42_{stamp}.json": {**integrity_after, "unchanged_vs_start": unchanged},
        f"historical_crosswalk_summary_b42_{stamp}.json": crosswalk_summary,
        f"institutional_temporal_provenance_audit_b42_{stamp}.json": temporal,
        f"duplicate_group_scientific_classification_b42_{stamp}.json": dup_class,
        f"duplicate_group_evidence_classification_b42_{stamp}.json": dup_evidence,
        f"scientific_corpus_views_manifest_b42_{stamp}.json": views_manifest,
        f"document_typology_audit_b42_{stamp}.json": typology,
        f"pertinence_review_queue_b42_{stamp}.json": {
            "schema_version": "pertinence_review_queue_v2",
            "wave": "B42",
            "count": len(pertinence),
            "with_publication_date": sum(1 for p in pertinence if p.get("publication_date")),
            "documents": pertinence,
        },
        f"institutional_recovery_execution_b42_{stamp}.json": recovery_exec,
        f"candidate_freeze_readiness_b42_{stamp}.json": readiness,
        f"candidate_documental_baseline_b42_{stamp}.json": baseline,
        f"expansion_execution_checkpoint_b42_{stamp}.json": {
            "wave": "B42",
            "inventory_stamp": _B39_STAMP,
            "candidate_ids": len(documents),
            "benchmark_hashes_unchanged": unchanged,
            "views": {k: v.get("unit_count") for k, v in view_pack["views"].items()},
        },
    }

    if args.dry_run:
        print(json.dumps({"stamp": stamp, "outputs": list(outputs_l2)}, indent=2))
        return 0

    ledger_path = _TRAIL / f"scientific_candidate_ledger_b42_{stamp}.jsonl"
    if ledger_path.exists():
        raise SystemExit(f"refusing to overwrite: {ledger_path}")
    with ledger_path.open("w", encoding="utf-8") as handle:
        for row in ledger_full.get("rows") or []:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")

    ledger_meta_path = _TRAIL / f"scientific_candidate_ledger_meta_b42_{stamp}.json"
    ledger_meta = {k: v for k, v in ledger_full.items() if k != "rows"}
    ledger_meta["ledger_jsonl"] = ledger_path.name

    for name, payload in outputs_l2.items():
        path = _TRAIL / name
        if path.exists() and path.stat().st_size > 0:
            raise SystemExit(f"refusing to overwrite: {path}")
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    ledger_meta_path.write_text(json.dumps(ledger_meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    formation_reports = formation / "reports"
    formation_reports.mkdir(parents=True, exist_ok=True)
    private_crosswalk = formation_reports / f"historical_candidate_crosswalk_private_b42_{stamp}.json"
    private_crosswalk.write_text(json.dumps(crosswalk, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    exposure_path = formation_reports / f"exposure_duplicate_protection_map_b42_{stamp}.json"
    exposure_path.write_text(json.dumps(exposure_map, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    builders = view_pack["builders"]
    comparison_md = _TRAIL / f"scientific_corpus_views_comparison_b42_{stamp}.md"
    lines = [
        "# Comparação estrutural das visões (B.42)",
        "",
        "| Indicador | V0 | V1 | V2 | V2norm UTC | V2norm local | V3_H | V3_E |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
        f"| Unidades | {builders['V0'].unit_count} | {builders['V1'].unit_count} | {builders['V2'].unit_count} | {builders['V2norm_UTC'].unit_count} | {builders['V2norm_local'].unit_count} | {builders['V3_H'].unit_count} | {builders['V3_E'].unit_count} |",
        f"| Dias | {_count_temporal(builders['V0'].units)['days_with_units']} | {_count_temporal(builders['V1'].units)['days_with_units']} | {_count_temporal(builders['V2'].units)['days_with_units']} | {_count_temporal(builders['V2norm_UTC'].units)['days_with_units']} | {_count_temporal(builders['V2norm_local'].units)['days_with_units']} | {_count_temporal(builders['V3_H'].units)['days_with_units']} | {_count_temporal(builders['V3_E'].units)['days_with_units']} |",
        "",
        f"V4 unidades históricas: **{builders['V4'].unit_count}**.",
    ]
    comparison_md.write_text("\n".join(lines) + "\n", encoding="utf-8")

    freeze_summary = _TRAIL / f"candidate_freeze_package_summary_b42_{stamp}.md"
    freeze_summary.write_text(
        "\n".join(
            [
                "# Pacote de congelamento candidato (B.42)",
                "",
                f"Decisão documental: **{readiness.get('documental_baseline_decision')}**.",
                f"Ledger: {ledger_full.get('row_count')} linhas; fail-closed: {ledger_full.get('fail_closed')}.",
                f"Gates: {json.dumps(readiness.get('gates'), ensure_ascii=False)}",
                "",
                "Sem promoção oficial; sem rotulação.",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    (_TRAIL / "PROPOSTA_METODOLOGICA_UNIDADE_INFORMACIONAL_B42.md").write_text(
        "\n".join(
            [
                "# Proposta metodológica — unidade informacional (B.42)",
                "",
                "Evolução da B.41 com V3-E conservadora (níveis E0–E3) e crosswalk/V4 alinhados.",
                "",
                "| Visão | Unidades (B.42 run) |",
                "|---|---:|",
                *[f"| {k} | {v.get('unit_count')} |" for k, v in view_pack["views"].items()],
                "",
                "Decisão de unidade informacional permanece **pendente de aprovação do orientador**.",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    print(
        json.dumps(
            {
                "stamp": stamp,
                "views": {k: v.get("unit_count") for k, v in view_pack["views"].items()},
                "readiness": readiness.get("documental_baseline_decision"),
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())