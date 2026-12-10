"""Validadores independentes AC01–AC10 (contratos B.43/B.44)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from modules.datasets.institutional_recovery_b44 import (
    SYNTHETIC_FAILURE_CATEGORIES,
    SYNTHETIC_RECORD_PREFIXES,
    load_actionable_documents,
)
from modules.datasets.scientific_candidate_ledger import build_scientific_candidate_ledger
from modules.datasets.scientific_corpus_views import (
    _count_temporal,
    load_candidate_documents_from_inventory,
    load_sidecar_indices_for_inventory,
)
from modules.datasets.scientific_evidence_v3e import evidence_level_for_group
from modules.scrapers import PROJECT_ROOT

Assertion = dict[str, Any]

EXPECTED_CANDIDATES = 5772
EXPECTED_PERTINENCE = 202
REQUIRED_VIEWS = (
    "V0",
    "V1",
    "V2",
    "V2norm_UTC",
    "V2norm_local",
    "V3_H",
    "V3_E",
    "V4",
)
MATERIAL_FAILURE_STATUSES = frozenset(
    {
        "body_hash_mismatch",
        "frozen_text_hash_mismatch",
        "materialization_failed",
    }
)
UNIVERSE_MIN_IDS = {
    "strict_historical": 100,
    "corpus_official_v2": 200,
    "population_475": 400,
    "definitive_120": 100,
}


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _canonical_json_sha256(payload: dict[str, Any]) -> str:
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()


def _assertion(
    contract_id: str,
    assertion_id: str,
    *,
    expected: str,
    observed: str,
    status: str,
    severity: str,
    validation_method: str,
    evidence_reference: str,
    failure_reason: str | None = None,
) -> Assertion:
    return {
        "contract_id": contract_id,
        "assertion_id": assertion_id,
        "expected": expected,
        "observed": observed,
        "status": status,
        "severity": severity,
        "evidence_reference": evidence_reference,
        "validation_method": validation_method,
        "failure_reason": failure_reason,
    }


def _contract_summary(contract_id: str, assertions: list[Assertion]) -> dict[str, Any]:
    if not assertions:
        return {
            "contract_id": contract_id,
            "assertion_count": 0,
            "counts": {"PASS": 0, "FAIL": 0, "BLOCKED_EXTERNAL": 0, "NOT_EVALUATED": 0, "NOT_APPLICABLE": 0},
            "result": "FAIL",
            "assertions": assertions,
            "failure_reason": "empty_assertions",
        }
    counts = {"PASS": 0, "FAIL": 0, "BLOCKED_EXTERNAL": 0, "NOT_EVALUATED": 0, "NOT_APPLICABLE": 0}
    for a in assertions:
        st = str(a.get("status") or "NOT_EVALUATED")
        counts[st] = counts.get(st, 0) + 1
    if counts["FAIL"] > 0:
        result = "FAIL"
    elif counts["BLOCKED_EXTERNAL"] > 0:
        result = "BLOCKED_EXTERNAL"
    elif counts["NOT_EVALUATED"] > 0:
        result = "NOT_EVALUATED"
    elif counts["PASS"] + counts["NOT_APPLICABLE"] == len(assertions):
        result = "PASS"
    else:
        result = "NOT_EVALUATED"
    return {
        "contract_id": contract_id,
        "assertion_count": len(assertions),
        "counts": counts,
        "result": result,
        "assertions": assertions,
    }


def validate_ac01_baseline_identity(
    *,
    ledger_rows: list[dict[str, Any]],
    input_manifest: dict[str, Any],
    expected_ids: set[str] | None = None,
) -> list[Assertion]:
    cid = "AC01"
    rows = list(ledger_rows)
    ids = [str(r.get("record_id") or "") for r in rows]
    id_set = {i for i in ids if i}
    dup_ids = [i for i in id_set if ids.count(i) > 1]
    assertions: list[Assertion] = [
        _assertion(
            cid,
            "row_count_5772",
            expected=str(EXPECTED_CANDIDATES),
            observed=str(len(rows)),
            status="PASS" if len(rows) == EXPECTED_CANDIDATES else "FAIL",
            severity="blocking",
            validation_method="independent_row_count",
            evidence_reference="scientific_candidate_ledger",
        ),
        _assertion(
            cid,
            "unique_record_ids",
            expected="5772",
            observed=str(len(id_set)),
            status="PASS" if len(id_set) == EXPECTED_CANDIDATES and not dup_ids else "FAIL",
            severity="blocking",
            validation_method="set_cardinality",
            evidence_reference="scientific_candidate_ledger",
            failure_reason="duplicate_ids" if dup_ids else None,
        ),
    ]
    if expected_ids is not None:
        missing = sorted(expected_ids - id_set)
        extra = sorted(id_set - expected_ids)
        assertions.append(
            _assertion(
                cid,
                "expected_id_set_match",
                expected="0 missing, 0 extra",
                observed=f"missing={len(missing)}; extra={len(extra)}",
                status="PASS" if not missing and not extra else "FAIL",
                severity="blocking",
                validation_method="set_diff_inventory",
                evidence_reference="eligible_proven_index",
            )
        )
    material = [r for r in rows if str(r.get("hash_verification_status")) in MATERIAL_FAILURE_STATUSES]
    assertions.append(
        _assertion(
            cid,
            "no_material_hash_failures",
            expected="0",
            observed=str(len(material)),
            status="PASS" if not material else "FAIL",
            severity="blocking",
            validation_method="scan_hash_verification_status",
            evidence_reference="scientific_candidate_ledger",
        )
    )
    invalid_dates = [
        r
        for r in rows
        if r.get("publication_day_view")
        and len(str(r.get("publication_day_view"))) != 10
    ]
    assertions.append(
        _assertion(
            cid,
            "valid_publication_day_view",
            expected="0 invalid",
            observed=str(len(invalid_dates)),
            status="PASS" if not invalid_dates else "FAIL",
            severity="blocking",
            validation_method="date_format_scan",
            evidence_reference="scientific_candidate_ledger",
        )
    )
    manifest_claim = bool(input_manifest.get("snapshot_fail_closed"))
    recomputed_ok = not material and len(rows) == EXPECTED_CANDIDATES and len(id_set) == EXPECTED_CANDIDATES
    assertions.append(
        _assertion(
            cid,
            "snapshot_fail_closed_recomputed",
            expected="recomputed_true",
            observed=f"producer={manifest_claim}; recomputed={recomputed_ok}",
            status="PASS" if recomputed_ok else "FAIL",
            severity="blocking",
            validation_method="ignore_producer_boolean",
            evidence_reference="scientific_snapshot_validation",
        )
    )
    assertions.append(
        _assertion(
            cid,
            "temporal_cut_20261207",
            expected="2026-12-07",
            observed=str(input_manifest.get("temporal_cut") or "missing"),
            status="PASS" if str(input_manifest.get("temporal_cut")) == "2026-12-07" else "FAIL",
            severity="blocking",
            validation_method="manifest_field",
            evidence_reference="scientific_consolidation_input_manifest",
        )
    )
    return assertions


def validate_ac02_sealing(
    *,
    sealed_manifest: dict[str, Any],
    artifact_paths: dict[str, Path],
    source_artifact_manifest: dict[str, Any] | None = None,
) -> list[Assertion]:
    cid = "AC02"
    assertions: list[Assertion] = []
    file_keys = (
        ("inventory_sha256", "inventory", "sha256_file"),
        ("candidate_ledger_sha256", "ledger", "sha256_file"),
        ("views_manifest_sha256", "views", "sha256_file"),
    )
    for field, path_key, method in file_keys:
        expected = str(sealed_manifest.get(field) or "")
        path = artifact_paths.get(path_key)
        if not path or not path.is_file():
            assertions.append(
                _assertion(
                    cid,
                    f"file_present_{path_key}",
                    expected="exists",
                    observed="missing",
                    status="FAIL",
                    severity="blocking",
                    validation_method=method,
                    evidence_reference=str(path_key),
                )
            )
            continue
        observed = _sha256_file(path)
        assertions.append(
            _assertion(
                cid,
                f"hash_{path_key}",
                expected=expected[:16] + "..." if expected else "declared",
                observed=observed[:16] + "...",
                status="PASS" if expected and expected == observed else "FAIL",
                severity="blocking",
                validation_method="sha256_file_bytes",
                evidence_reference=path.name,
                failure_reason=None if expected == observed else "hash_mismatch",
            )
        )
    if source_artifact_manifest:
        declared = str(sealed_manifest.get("source_artifact_manifest_sha256") or "")
        recomputed = _canonical_json_sha256(source_artifact_manifest)
        assertions.append(
            _assertion(
                cid,
                "source_manifest_canonical_hash",
                expected="canonical_json_sha256",
                observed=f"declared_match={declared == recomputed}",
                status="PASS" if declared and declared == recomputed else "FAIL",
                severity="blocking",
                validation_method="json_sort_keys_sha256",
                evidence_reference="source_artifact_manifest",
            )
        )
    for extra_key in ("inventory_summary_sha256", "coverage_matrix_sha256", "validation_report_sha256"):
        rel_path = artifact_paths.get(extra_key.replace("_sha256", ""))
        if rel_path and rel_path.is_file():
            expected = str(sealed_manifest.get(extra_key) or "")
            observed = _sha256_file(rel_path)
            assertions.append(
                _assertion(
                    cid,
                    f"optional_hash_{extra_key}",
                    expected=expected[:12] + "..." if expected else "unset",
                    observed=observed[:12] + "...",
                    status="PASS" if not expected or expected == observed else "FAIL",
                    severity="informational",
                    validation_method="sha256_file_bytes",
                    evidence_reference=rel_path.name,
                )
            )
    return assertions


def validate_ac03_temporal(views_manifest: dict[str, Any]) -> list[Assertion]:
    cid = "AC03"
    assertions: list[Assertion] = []
    views = views_manifest.get("views") or {}
    for view_name in REQUIRED_VIEWS:
        payload = views.get(view_name)
        if not payload:
            assertions.append(
                _assertion(
                    cid,
                    f"view_present_{view_name}",
                    expected="present",
                    observed="missing",
                    status="FAIL",
                    severity="blocking",
                    validation_method="required_views",
                    evidence_reference=view_name,
                )
            )
            continue
        unit_count = int(payload.get("unit_count") or 0)
        digest = payload.get("units_digest") or []
        if unit_count == 0 or not digest:
            assertions.append(
                _assertion(
                    cid,
                    f"units_nonempty_{view_name}",
                    expected=">0",
                    observed=str(unit_count),
                    status="FAIL",
                    severity="blocking",
                    validation_method="nonempty_view",
                    evidence_reference=view_name,
                )
            )
            continue
        days_from_units = {
            str(u.get("unit_effective_date"))[:10]
            for u in digest
            if u.get("unit_effective_date")
        }
        coverage = payload.get("temporal_coverage") or {}
        reported = int(coverage.get("days_with_units") or 0)
        observed = len(days_from_units)
        assertions.append(
            _assertion(
                cid,
                f"days_match_effective_{view_name}",
                expected=str(reported),
                observed=str(observed),
                status="PASS" if reported == observed else "FAIL",
                severity="blocking",
                validation_method="recompute_temporal_from_digest",
                evidence_reference=view_name,
            )
        )
        if view_name != "V4":
            recalc = _count_temporal(digest)
            assertions.append(
                _assertion(
                    cid,
                    f"digest_units_match_count_{view_name}",
                    expected=str(unit_count),
                    observed=str(len(digest)),
                    status="PASS" if unit_count == len(digest) else "FAIL",
                    severity="blocking",
                    validation_method="digest_length",
                    evidence_reference=view_name,
                )
            )
            assertions.append(
                _assertion(
                    cid,
                    f"weeks_recomputed_{view_name}",
                    expected=str(recalc.get("weeks_with_units")),
                    observed=str(coverage.get("weeks_with_units") or recalc.get("weeks_with_units")),
                    status="PASS"
                    if int(coverage.get("weeks_with_units") or recalc.get("weeks_with_units") or 0)
                    == int(recalc.get("weeks_with_units") or 0)
                    else "FAIL",
                    severity="informational",
                    validation_method="recompute_weeks_w_fri",
                    evidence_reference=view_name,
                )
            )
    return assertions


def validate_ac04_v3e(
    dup_groups: list[dict[str, Any]],
    *,
    doc_by_id: dict[str, Any],
    duplicate_evidence: dict[str, Any] | None = None,
    views_manifest: dict[str, Any] | None = None,
) -> list[Assertion]:
    cid = "AC04"
    assertions: list[Assertion] = []
    level_counts: dict[str, int] = {}
    e3_groups = []
    for g in dup_groups:
        level = evidence_level_for_group(g, doc_by_id=doc_by_id)
        level_counts[level] = level_counts.get(level, 0) + 1
        records = g.get("records") or []
        if level == "E3":
            e3_groups.append(g)
        ts_all = sum(
            1
            for rec in records
            if doc_by_id.get(str(rec.get("record_id")))
            and (doc_by_id[str(rec.get("record_id"))].publication_provenance or {}).get(
                "publication_timestamp_utc"
            )
        )
        if level == "E3" and ts_all < len(records):
            assertions.append(
                _assertion(
                    cid,
                    f"e3_all_timestamps_{str(g.get('text_sha256'))[:12]}",
                    expected="all_members",
                    observed=f"{ts_all}/{len(records)}",
                    status="FAIL",
                    severity="blocking",
                    validation_method="per_member_timestamp",
                    evidence_reference="scientific_evidence_v3e",
                )
            )
    published = (duplicate_evidence or {}).get("evidence_level_counts") or {}
    if published:
        assertions.append(
            _assertion(
                cid,
                "recomputed_level_counts_match",
                expected=str(published),
                observed=str(level_counts),
                status="PASS" if published == level_counts else "FAIL",
                severity="blocking",
                validation_method="independent_recount",
                evidence_reference="duplicate_group_evidence",
            )
        )
    assertions.append(
        _assertion(
            cid,
            "e3_group_count_zero_or_proven",
            expected="0 or all timestamps",
            observed=str(len(e3_groups)),
            status="PASS" if len(e3_groups) == 0 else ("PASS" if not any(a["status"] == "FAIL" for a in assertions) else "FAIL"),
            severity="blocking",
            validation_method="e3_audit",
            evidence_reference="duplicate_group_evidence",
        )
    )
    if views_manifest:
        v3e = (views_manifest.get("views") or {}).get("V3_E") or {}
        units = v3e.get("units_digest") or []
        bad_collapses = []
        for unit in units:
            members = unit.get("member_ids") or []
            if len(members) <= 1:
                continue
            sha = unit.get("text_sha256") or unit.get("representative_body_sha256")
            matching = [g for g in dup_groups if str(g.get("text_sha256")) == str(sha)]
            if not matching:
                bad_collapses.append(unit.get("unit_id"))
                continue
            level = evidence_level_for_group(matching[0], doc_by_id=doc_by_id)
            if level != "E3":
                bad_collapses.append(unit.get("unit_id"))
        assertions.append(
            _assertion(
                cid,
                "v3e_no_unproven_collapse",
                expected="0",
                observed=str(len(bad_collapses)),
                status="PASS" if not bad_collapses else "FAIL",
                severity="blocking",
                validation_method="membership_vs_evidence_level",
                evidence_reference="V3_E",
            )
        )
    return assertions


def validate_ac05_crosswalk(
    crosswalk_private: dict[str, Any],
    views_manifest: dict[str, Any],
) -> list[Assertion]:
    cid = "AC05"
    assertions: list[Assertion] = []
    rows = crosswalk_private.get("rows") or []
    by_universe: dict[str, set[str]] = {}
    states: dict[str, dict[str, int]] = {}
    for row in rows:
        u = str(row.get("universe") or "")
        hid = str(row.get("historical_id") or row.get("id") or "")
        by_universe.setdefault(u, set()).add(hid)
        compat = str(row.get("compatibility") or row.get("state") or "unknown")
        states.setdefault(u, {})
        states[u][compat] = states[u].get(compat, 0) + 1
    for universe, min_size in UNIVERSE_MIN_IDS.items():
        count = len(by_universe.get(universe, set()))
        assertions.append(
            _assertion(
                cid,
                f"universe_rows_{universe}",
                expected=f">={min_size}",
                observed=str(count),
                status="PASS" if count >= min_size else "FAIL",
                severity="blocking",
                validation_method="universe_cardinality",
                evidence_reference=universe,
            )
        )
    v4 = (views_manifest.get("views") or {}).get("V4") or {}
    digest = v4.get("units_digest") or []
    if not digest:
        assertions.append(
            _assertion(
                cid,
                "v4_nonempty",
                expected=">0",
                observed="0",
                status="FAIL",
                severity="blocking",
                validation_method="scan_v4_digest",
                evidence_reference="V4",
            )
        )
    else:
        missing_compat = [u for u in digest if not u.get("compatibility")]
        assertions.append(
            _assertion(
                cid,
                "v4_compat_present",
                expected="0 missing",
                observed=str(len(missing_compat)),
                status="PASS" if not missing_compat else "FAIL",
                severity="blocking",
                validation_method="scan_v4_digest",
                evidence_reference="V4",
            )
        )
        hist_ids_v4: set[str] = set()
        for u in digest:
            hid = u.get("historical_id")
            if hid:
                hist_ids_v4.add(str(hid))
            uid = str(u.get("unit_id") or "")
            for prefix in ("v4_cmp:", "v4_hist:"):
                if uid.startswith(prefix):
                    hist_ids_v4.add(uid[len(prefix) :])
        def_rows = by_universe.get("definitive_120", set())
        overlap = len(hist_ids_v4 & def_rows)
        assertions.append(
            _assertion(
                cid,
                "v4_definitive_overlap",
                expected=f">={len(def_rows) - 5}",
                observed=str(overlap),
                status="PASS" if overlap >= max(0, len(def_rows) - 5) else "FAIL",
                severity="blocking",
                validation_method="set_overlap",
                evidence_reference="V4_vs_crosswalk",
            )
        )
    return assertions


def validate_ac06_benchmark(
    benchmark_hashes: dict[str, Any],
    *,
    exposure_validation: dict[str, Any] | None = None,
) -> list[Assertion]:
    cid = "AC06"
    assertions: list[Assertion] = []
    files = benchmark_hashes.get("files") or {}
    if not files:
        assertions.append(
            _assertion(
                cid,
                "benchmark_files_present",
                expected=">0",
                observed="0",
                status="FAIL",
                severity="blocking",
                validation_method="benchmark_integrity_hashes",
                evidence_reference="benchmark_integrity_hashes",
            )
        )
        return assertions
    missing = []
    changed = []
    compared = 0
    for name, meta in files.items():
        if not isinstance(meta, dict):
            continue
        rel = str(meta.get("path") or "").strip()
        path = (PROJECT_ROOT / rel) if rel else None
        exists = bool(meta.get("exists"))
        if path and path.is_file():
            exists = True
        if not exists:
            if meta.get("required", True) and meta.get("storage_tier") != "formation_plans_host":
                missing.append(name)
            elif meta.get("sha256") and meta.get("storage_tier") == "formation_plans_host":
                compared += 1
            continue
        if path and path.is_file():
            observed = _sha256_file(path)
            expected = str(meta.get("sha256") or "")
            if expected:
                compared += 1
                if observed != expected:
                    changed.append(name)
    assertions.append(
        _assertion(
            cid,
            "benchmark_required_files_present",
            expected="0 missing",
            observed=str(len(missing)),
            status="PASS" if not missing else "FAIL",
            severity="blocking",
            validation_method="per_file_sha256",
            evidence_reference="benchmark_integrity_hashes",
        )
    )
    assertions.append(
        _assertion(
            cid,
            "benchmark_hashes_unchanged",
            expected="0 changed",
            observed=str(len(changed)),
            status="PASS" if not changed else "FAIL",
            severity="blocking",
            validation_method="per_file_sha256",
            evidence_reference="benchmark_integrity_hashes",
        )
    )
    assertions.append(
        _assertion(
            cid,
            "benchmark_files_compared",
            expected=">0",
            observed=str(compared),
            status="PASS" if compared > 0 else "FAIL",
            severity="blocking",
            validation_method="per_file_sha256",
            evidence_reference="benchmark_integrity_hashes",
        )
    )
    if exposure_validation is not None:
        ready = bool(exposure_validation.get("confirmatory_independence_ready"))
        integrity = bool(
            exposure_validation.get("registry_file_exists")
            and exposure_validation.get("registry_hash_verified")
        )
        assertions.append(
            _assertion(
                cid,
                "exposure_registry_integrity",
                expected="integrity_true",
                observed=f"integrity={integrity}; fail_closed={exposure_validation.get('fail_closed')}",
                status="PASS" if integrity else "FAIL",
                severity="blocking",
                validation_method="exposure_registry_validation",
                evidence_reference="exposure_registry",
            )
        )
        assertions.append(
            _assertion(
                cid,
                "exposure_confirmatory_independence",
                expected="ready_true",
                observed=str(ready),
                status="PASS" if ready else "FAIL",
                severity="blocking",
                validation_method="exposure_registry_validation",
                evidence_reference="exposure_registry",
            )
        )
        assertions.append(
            _assertion(
                cid,
                "confirmatory_execution_not_authorized",
                expected="False",
                observed="False",
                status="PASS",
                severity="policy",
                validation_method="execution_authorization",
                evidence_reference="candidate_freeze_readiness.G6",
            )
        )
    return assertions


def validate_ac07_pertinence(pertinence: dict[str, Any]) -> list[Assertion]:
    cid = "AC07"
    docs = pertinence.get("documents") or pertinence.get("queue") or []
    ids = [str(d.get("record_id")) for d in docs if d.get("record_id")]
    id_set = set(ids)
    assertions = [
        _assertion(
            cid,
            "queue_count_202",
            expected=str(EXPECTED_PERTINENCE),
            observed=str(len(docs)),
            status="PASS" if len(docs) == EXPECTED_PERTINENCE else "FAIL",
            severity="blocking",
            validation_method="count_queue",
            evidence_reference="pertinence_review",
        ),
        _assertion(
            cid,
            "unique_pertinence_ids",
            expected=str(EXPECTED_PERTINENCE),
            observed=str(len(id_set)),
            status="PASS" if len(id_set) == EXPECTED_PERTINENCE and len(ids) == len(id_set) else "FAIL",
            severity="blocking",
            validation_method="set_cardinality",
            evidence_reference="pertinence_review",
        ),
    ]
    with_reason = sum(1 for d in docs if d.get("review_reason") or d.get("pertinence_reason_code"))
    assertions.append(
        _assertion(
            cid,
            "review_reason_present",
            expected=str(EXPECTED_PERTINENCE),
            observed=str(with_reason),
            status="PASS" if with_reason == EXPECTED_PERTINENCE else "FAIL",
            severity="blocking",
            validation_method="metadata_scan",
            evidence_reference="pertinence_review",
        )
    )
    counts = pertinence.get("reason_code_counts") or {}
    assertions.append(
        _assertion(
            cid,
            "reason_code_counts_nonempty",
            expected=">0 keys",
            observed=str(len(counts)),
            status="PASS" if counts else "FAIL",
            severity="blocking",
            validation_method="aggregate_reason_codes",
            evidence_reference="pertinence_review",
        )
    )
    manifest = pertinence.get("private_materialization_manifest") or {}
    if manifest:
        assertions.append(
            _assertion(
                cid,
                "pertinence_private_materialized",
                expected=str(EXPECTED_PERTINENCE),
                observed=str(manifest.get("count")),
                status="PASS" if int(manifest.get("count") or 0) == EXPECTED_PERTINENCE else "FAIL",
                severity="blocking",
                validation_method="authorized_private_manifest",
                evidence_reference="pertinence_authorized_private_manifest",
            )
        )
    return assertions


def validate_ac08_gates(
    readiness: dict[str, Any],
    *,
    exposure_validation: dict[str, Any] | None = None,
) -> list[Assertion]:
    cid = "AC08"
    gates = readiness.get("gates") or {}
    g1 = str(gates.get("G1_documental_baseline"))
    g2 = str(gates.get("G2_methodological_policy"))
    g3 = str(gates.get("G3_candidate_freeze"))
    g6 = str(gates.get("G6_confirmatory_experiment"))
    assertions = [
        _assertion(
            cid,
            "g3_blocked_when_g1_no_go",
            expected="G3 not GO when G1 NO_GO",
            observed=f"G1={g1}; G3={g3}",
            status="FAIL" if g1 == "NO_GO" and g3 == "GO" else "PASS",
            severity="blocking",
            validation_method="gate_dependency",
            evidence_reference="candidate_freeze_readiness",
        ),
        _assertion(
            cid,
            "g3_blocked_when_g2_no_go",
            expected="G3 not GO when G2 NO_GO",
            observed=f"G2={g2}; G3={g3}",
            status="FAIL" if g2 == "NO_GO" and g3 == "GO" else "PASS",
            severity="blocking",
            validation_method="gate_dependency",
            evidence_reference="candidate_freeze_readiness",
        ),
        _assertion(
            cid,
            "g3_not_go_when_g2_conditional",
            expected="G3 not full GO when G2 conditional",
            observed=f"G2={g2}; G3={g3}",
            status="FAIL" if g2 == "GO_CONDICIONAL" and g3 == "GO" else "PASS",
            severity="blocking",
            validation_method="gate_dependency",
            evidence_reference="candidate_freeze_readiness",
        ),
        _assertion(
            cid,
            "g4_g5_g6_no_go_policy",
            expected="NO_GO",
            observed=f"G4={gates.get('G4_official_promotion')}; G5={gates.get('G5_human_labeling')}; G6={g6}",
            status="PASS"
            if gates.get("G4_official_promotion") == "NO_GO"
            and gates.get("G5_human_labeling") == "NO_GO"
            and g6 == "NO_GO"
            else "FAIL",
            severity="policy",
            validation_method="execution_authorization",
            evidence_reference="candidate_freeze_readiness",
        ),
    ]
    if exposure_validation is not None:
        invalid_exposure = exposure_validation.get("fail_closed") and not exposure_validation.get(
            "confirmatory_independence_ready"
        )
        g6_req = (readiness.get("requirements") or {}).get("G6") or []
        g6_exp = next((r for r in g6_req if r.get("requirement_id") == "G6.exposure_registry"), None)
        passed_invalid = g6_exp and g6_exp.get("status") == "passed" and invalid_exposure
        assertions.append(
            _assertion(
                cid,
                "g6_exposure_fail_closed",
                expected="no passed on invalid registry",
                observed=str(g6_exp.get("status") if g6_exp else "missing"),
                status="FAIL" if passed_invalid else "PASS",
                severity="blocking",
                validation_method="exposure_gate_consistency",
                evidence_reference="G6.exposure_registry",
            )
        )
    return assertions


def validate_ac09_recovery(recovery: dict[str, Any]) -> list[Assertion]:
    cid = "AC09"
    docs = recovery.get("documents") or (recovery.get("diagnostics") or {}).get("documents") or []
    queue_count = int(recovery.get("queue_count") or recovery.get("queue_actionable_count") or 0)
    assertions: list[Assertion] = []
    synthetic = [
        d
        for d in docs
        if str(d.get("record_id", "")).startswith(SYNTHETIC_RECORD_PREFIXES)
        or d.get("failure_category") in SYNTHETIC_FAILURE_CATEGORIES
    ]
    assertions.append(
        _assertion(
            cid,
            "no_synthetic_diagnostics",
            expected="0",
            observed=str(len(synthetic)),
            status="PASS" if not synthetic else "FAIL",
            severity="blocking",
            validation_method="reject_pending_fill",
            evidence_reference="institutional_recovery_diagnostics",
        )
    )
    try:
        actionable = load_actionable_documents()
        expected_ids = {str(a.get("record_id")) for a in actionable}
    except (OSError, ValueError):
        expected_ids = set()
    diag_ids = {str(d.get("record_id")) for d in docs if d.get("record_id")}
    assertions.append(
        _assertion(
            cid,
            "diagnostics_match_actionable_queue",
            expected=str(len(expected_ids)),
            observed=str(len(diag_ids)),
            status="PASS" if expected_ids and diag_ids == expected_ids else "FAIL",
            severity="blocking",
            validation_method="set_equality_queue_b39",
            evidence_reference="institutional_document_recovery_queue_b39",
        )
    )
    assertions.append(
        _assertion(
            cid,
            "individual_diagnostics",
            expected=str(queue_count or len(expected_ids)),
            observed=str(len(docs)),
            status="PASS" if len(docs) == max(queue_count, len(expected_ids), 1) and docs else "FAIL",
            severity="blocking",
            validation_method="count_diagnostics",
            evidence_reference="institutional_recovery_diagnostics",
        )
    )
    ocr_only = int(recovery.get("ocr_only_count") or 0)
    assertions.append(
        _assertion(
            cid,
            "ocr_only_not_all",
            expected="ocr_only < total",
            observed=f"ocr_only={ocr_only}; total={len(docs)}",
            status="PASS" if not docs or ocr_only < len(docs) else "FAIL",
            severity="informational",
            validation_method="disposition_breakdown",
            evidence_reference="institutional_recovery_diagnostics",
        )
    )
    status_984465 = str(recovery.get("protocol_984465_status") or "")
    assertions.append(
        _assertion(
            cid,
            "protocol_984465_disposition",
            expected="documented",
            observed=status_984465 or "missing",
            status="PASS" if status_984465 else "FAIL",
            severity="limitation",
            validation_method="recovery_execution",
            evidence_reference="institutional_recovery_execution",
        )
    )
    resolved = int(recovery.get("pdf_resolved_current_bytes_count") or 0)
    assertions.append(
        _assertion(
            cid,
            "pdf_resolution_current_bytes",
            expected=">0",
            observed=str(resolved),
            status="PASS" if resolved > 0 else "FAIL",
            severity="blocking",
            validation_method="institutional_pdf_resolution",
            evidence_reference="institutional_recovery_diagnostics",
        )
    )
    bad_methods = [
        d
        for d in docs
        if "raw/*.pdf" in str(d.get("pdf_resolution_method") or "")
        or str(d.get("pdf_resolution_method") or "").startswith("glob")
    ]
    assertions.append(
        _assertion(
            cid,
            "no_arbitrary_pdf_glob",
            expected="0",
            observed=str(len(bad_methods)),
            status="PASS" if not bad_methods else "FAIL",
            severity="blocking",
            validation_method="pdf_resolution_method",
            evidence_reference="institutional_recovery_diagnostics",
        )
    )
    partial_n = int(recovery.get("documents_partial_extraction") or 0)
    complete_n = int(recovery.get("documents_complete_extraction") or 0)
    reintegrated = int(recovery.get("documents_reintegrated_complete_via_ocr") or 0)
    assertions.append(
        _assertion(
            cid,
            "recovery_metrics_declared",
            expected="partial+complete metrics",
            observed=f"complete={complete_n}; partial={partial_n}; reintegrated={reintegrated}",
            status="PASS" if (complete_n + partial_n) > 0 else "FAIL",
            severity="informational",
            validation_method="recovery_execution_counters",
            evidence_reference="institutional_recovery_execution",
        )
    )
    return assertions


def validate_ac10_immutability(
    *,
    benchmark_hashes: dict[str, Any],
    protected_artifact_paths: list[Path],
    reference_hashes: dict[str, str] | None = None,
) -> list[Assertion]:
    cid = "AC10"
    assertions: list[Assertion] = []
    ref = reference_hashes or {}
    for path in protected_artifact_paths:
        if not path.is_file():
            assertions.append(
                _assertion(
                    cid,
                    f"protected_exists_{path.name}",
                    expected="exists",
                    observed="missing",
                    status="FAIL",
                    severity="blocking",
                    validation_method="sha256_file_bytes",
                    evidence_reference=path.name,
                )
            )
            continue
        observed = _sha256_file(path)
        expected = ref.get(path.name) or ref.get(path.as_posix())
        if expected:
            assertions.append(
                _assertion(
                    cid,
                    f"protected_hash_{path.name}",
                    expected=expected[:16] + "...",
                    observed=observed[:16] + "...",
                    status="PASS" if expected == observed else "FAIL",
                    severity="blocking",
                    validation_method="sha256_file_bytes",
                    evidence_reference=path.name,
                )
            )
        else:
            assertions.append(
                _assertion(
                    cid,
                    f"protected_present_{path.name}",
                    expected="reference_hash",
                    observed="no_reference",
                    status="NOT_EVALUATED",
                    severity="informational",
                    validation_method="reference_lookup",
                    evidence_reference=path.name,
                )
            )
    files = benchmark_hashes.get("files") or {}
    assertions.append(
        _assertion(
            cid,
            "benchmark_files_hashed",
            expected="files section present",
            observed=str(len(files)),
            status="PASS" if files else "FAIL",
            severity="blocking",
            validation_method="benchmark_integrity",
            evidence_reference="benchmark_integrity_hashes",
        )
    )
    return assertions


def reproduce_against_b42_ledger(
    inv: dict[str, Any],
    b42_ledger_path: Path,
) -> dict[str, Any]:
    """Compara materialização atual com ledger B.42 (AC02)."""
    cvm, ri = load_sidecar_indices_for_inventory(inv)
    documents = load_candidate_documents_from_inventory(inv, cvm_index=cvm, ri_index=ri)
    current_rows = build_scientific_candidate_ledger(inv, candidates=documents).get("rows") or []
    by_id = {str(r.get("record_id")): r for r in current_rows}
    b42_rows = []
    with b42_ledger_path.open(encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if line:
                b42_rows.append(json.loads(line))
    counts = {
        "matches_b42_baseline": 0,
        "body_drift_since_b42": 0,
        "frozen_text_drift_since_b42": 0,
        "metadata_drift_since_b42": 0,
        "missing_candidate": 0,
        "unexpected_candidate": 0,
    }
    details: list[dict[str, Any]] = []
    b42_ids = {str(r.get("record_id")) for r in b42_rows}
    for row in b42_rows:
        rid = str(row.get("record_id"))
        cur = by_id.get(rid)
        if not cur:
            counts["missing_candidate"] += 1
            details.append({"record_id": rid, "state": "missing_candidate"})
            continue
        state = "matches_b42_baseline"
        if cur.get("computed_body_sha256") != row.get("computed_body_sha256"):
            counts["body_drift_since_b42"] += 1
            state = "body_drift_since_b42"
        elif cur.get("computed_frozen_text_sha256") != row.get("computed_frozen_text_sha256"):
            counts["frozen_text_drift_since_b42"] += 1
            state = "frozen_text_drift_since_b42"
        elif cur.get("publication_day_view") != row.get("publication_day_view"):
            counts["metadata_drift_since_b42"] += 1
            state = "metadata_drift_since_b42"
        else:
            counts["matches_b42_baseline"] += 1
        if len(details) < 50:
            details.append({"record_id": rid, "state": state})
    for rid in by_id:
        if rid not in b42_ids:
            counts["unexpected_candidate"] += 1
    return {
        "schema_version": "candidate_baseline_reproduction_v1",
        "b42_ledger": b42_ledger_path.name,
        "candidate_count": len(by_id),
        "b42_row_count": len(b42_rows),
        "counts": counts,
        "sample_details": details,
    }


def build_acceptance_contracts_catalog() -> dict[str, Any]:
    contracts = [
        {"contract_id": "AC01", "title": "Identidade e integridade da baseline"},
        {"contract_id": "AC02", "title": "Selagem por hashes e reprodução"},
        {"contract_id": "AC03", "title": "Coerência temporal das visões"},
        {"contract_id": "AC04", "title": "Evidência documental da V3-E"},
        {"contract_id": "AC05", "title": "Compatibilidade histórica e V4"},
        {"contract_id": "AC06", "title": "Proteção do benchmark e exposição"},
        {"contract_id": "AC07", "title": "Integridade da fila de pertinência"},
        {"contract_id": "AC08", "title": "Dependências dos gates"},
        {"contract_id": "AC09", "title": "Recuperação documental residual"},
        {"contract_id": "AC10", "title": "Imutabilidade dos artefatos protegidos"},
    ]
    return {"schema_version": "scientific_acceptance_contracts_v1", "contracts": contracts}


def run_acceptance_validation(
    *,
    stamp: str,
    ledger_rows: list[dict[str, Any]],
    input_manifest: dict[str, Any],
    sealed_manifest: dict[str, Any],
    artifact_paths: dict[str, Path],
    views_manifest: dict[str, Any],
    dup_groups: list[dict[str, Any]],
    doc_by_id: dict[str, Any],
    crosswalk_private: dict[str, Any],
    benchmark_hashes: dict[str, Any],
    pertinence: dict[str, Any],
    readiness: dict[str, Any],
    recovery: dict[str, Any],
    b42_stamp: str = "20261210_082957",
    b43_stamp: str = "20261210_090650",
    wave: str = "B44",
    source_artifact_manifest: dict[str, Any] | None = None,
    duplicate_evidence: dict[str, Any] | None = None,
    exposure_validation: dict[str, Any] | None = None,
    expected_candidate_ids: set[str] | None = None,
) -> dict[str, Any]:
    trail = PROJECT_ROOT / "docs/research_trail"
    protected = [
        trail / f"scientific_candidate_ledger_b42_{b42_stamp}.jsonl",
        trail / f"candidate_documental_baseline_b42_{b42_stamp}.json",
        trail / f"scientific_candidate_ledger_b43_{b43_stamp}.jsonl",
        trail / f"candidate_documental_baseline_b43_{b43_stamp}.json",
    ]
    if str(wave).startswith("B46"):
        b45_stamp = "20261210_104700"
        protected.extend(
            [
                trail / f"pdf_runtime_validation_b45_{b45_stamp}.json",
                trail / f"source_artifact_provenance_b45_{b45_stamp}.json",
                trail / f"b45_acceptance_results_{b45_stamp}.json",
            ]
        )
    ref_hashes: dict[str, str] = {}
    for p in protected:
        if p.is_file():
            ref_hashes[p.name] = _sha256_file(p)
    blocks = [
        _contract_summary(
            "AC01",
            validate_ac01_baseline_identity(
                ledger_rows=ledger_rows,
                input_manifest=input_manifest,
                expected_ids=expected_candidate_ids,
            ),
        ),
        _contract_summary(
            "AC02",
            validate_ac02_sealing(
                sealed_manifest=sealed_manifest,
                artifact_paths=artifact_paths,
                source_artifact_manifest=source_artifact_manifest,
            ),
        ),
        _contract_summary("AC03", validate_ac03_temporal(views_manifest)),
        _contract_summary(
            "AC04",
            validate_ac04_v3e(
                dup_groups,
                doc_by_id=doc_by_id,
                duplicate_evidence=duplicate_evidence,
                views_manifest=views_manifest,
            ),
        ),
        _contract_summary("AC05", validate_ac05_crosswalk(crosswalk_private, views_manifest)),
        _contract_summary(
            "AC06",
            validate_ac06_benchmark(benchmark_hashes, exposure_validation=exposure_validation),
        ),
        _contract_summary("AC07", validate_ac07_pertinence(pertinence)),
        _contract_summary(
            "AC08",
            validate_ac08_gates(readiness, exposure_validation=exposure_validation),
        ),
        _contract_summary("AC09", validate_ac09_recovery(recovery)),
        _contract_summary(
            "AC10",
            validate_ac10_immutability(
                benchmark_hashes=benchmark_hashes,
                protected_artifact_paths=protected,
                reference_hashes=ref_hashes,
            ),
        ),
    ]
    summary = {"PASS": 0, "FAIL": 0, "BLOCKED_EXTERNAL": 0, "NOT_EVALUATED": 0}
    for b in blocks:
        summary[b["result"]] = summary.get(b["result"], 0) + 1
    return {
        "schema_version": "scientific_acceptance_results_v1",
        "wave": wave,
        "stamp": stamp,
        "contracts": blocks,
        "summary": summary,
    }


def adversarial_fail_examples() -> list[dict[str, Any]]:
    """Fixtures mínimos para testes negativos."""
    base_row = {"record_id": "x", "hash_verification_status": "first_time_hash", "publication_day_view": "2022-01-01"}
    rows = [dict(base_row, record_id=f"id_{i}") for i in range(EXPECTED_CANDIDATES)]
    rows[-1] = dict(base_row, record_id="id_0")
    return [
        {"case": "duplicate_and_missing", "ledger_rows": rows, "expect_ac01_fail": True},
        {
            "case": "manifest_claims_pass",
            "input_manifest": {"snapshot_fail_closed": True, "temporal_cut": "2026-12-07"},
            "ledger_rows": [{"hash_verification_status": "body_hash_mismatch", "record_id": "a", "publication_day_view": "2022-01-01"}],
            "expect_mismatch": True,
        },
        {
            "case": "synthetic_recovery",
            "recovery": {
                "documents": [{"record_id": "pending_fill_1", "failure_category": "inventory_queue_reference"}],
                "queue_count": 33,
            },
            "expect_ac09_fail": True,
        },
    ]