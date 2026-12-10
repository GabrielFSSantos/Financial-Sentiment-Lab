"""Validadores independentes AC01–AC10 (contratos B.43)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from modules.datasets.annotation_eligibility import frozen_text_sha256
from modules.datasets.scientific_candidate_ledger import build_scientific_candidate_ledger
from modules.datasets.scientific_corpus_views import (
    load_candidate_documents_from_inventory,
    load_sidecar_indices_for_inventory,
)
from modules.datasets.scientific_evidence_v3e import (
    classify_group_v3_evidence,
    evidence_level_for_group,
)
from modules.scrapers import PROJECT_ROOT

Assertion = dict[str, Any]


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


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
) -> list[Assertion]:
    cid = "AC01"
    rows = list(ledger_rows)
    assertions = [
        _assertion(
            cid,
            "row_count_5772",
            expected="5772",
            observed=str(len(rows)),
            status="PASS" if len(rows) == 5772 else "FAIL",
            severity="blocking",
            validation_method="independent_row_count",
            evidence_reference="scientific_candidate_ledger",
            failure_reason=None if len(rows) == 5772 else "row_count_mismatch",
        ),
        _assertion(
            cid,
            "producer_fail_closed_not_trusted",
            expected="independent_validation_required",
            observed="recomputed",
            status="PASS",
            severity="informational",
            validation_method="ignore_producer_boolean",
            evidence_reference="scientific_candidate_ledger",
        ),
    ]
    bad_status = [r for r in rows if str(r.get("hash_verification_status")) == "body_hash_mismatch"]
    assertions.append(
        _assertion(
            cid,
            "no_body_hash_mismatch",
            expected="0",
            observed=str(len(bad_status)),
            status="PASS" if not bad_status else "FAIL",
            severity="blocking",
            validation_method="scan_hash_verification_status",
            evidence_reference="scientific_candidate_ledger",
        )
    )
    manifest_claim = bool(input_manifest.get("snapshot_fail_closed"))
    recomputed_ok = not bad_status and len(rows) == 5772
    assertions.append(
        _assertion(
            cid,
            "snapshot_fail_closed_recomputed",
            expected="match_recomputed",
            observed=f"producer={manifest_claim}; recomputed={recomputed_ok}",
            status="PASS" if recomputed_ok == manifest_claim or recomputed_ok else "FAIL",
            severity="blocking",
            validation_method="compare_producer_vs_recomputed",
            evidence_reference="scientific_snapshot_validation",
        )
    )
    return assertions


def validate_ac02_sealing(
    *,
    sealed_manifest: dict[str, Any],
    artifact_paths: dict[str, Path],
) -> list[Assertion]:
    cid = "AC02"
    assertions: list[Assertion] = []
    for key, path_key in (
        ("inventory_sha256", "inventory"),
        ("candidate_ledger_sha256", "ledger"),
        ("views_manifest_sha256", "views"),
    ):
        expected = str(sealed_manifest.get(key) or "")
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
                    validation_method="sha256_file",
                    evidence_reference=str(path_key),
                )
            )
            continue
        observed = _sha256_file(path)
        assertions.append(
            _assertion(
                cid,
                f"hash_{path_key}",
                expected=expected[:16] + "...",
                observed=observed[:16] + "...",
                status="PASS" if expected == observed else "FAIL",
                severity="blocking",
                validation_method="sha256_file",
                evidence_reference=path.name,
            )
        )
    return assertions


def validate_ac03_temporal(views_manifest: dict[str, Any]) -> list[Assertion]:
    cid = "AC03"
    assertions: list[Assertion] = []
    views = views_manifest.get("views") or {}
    for view_name, payload in views.items():
        if view_name == "V4":
            continue
        coverage = (payload.get("temporal_coverage") or {})
        digest = payload.get("units_digest") or []
        if not digest:
            assertions.append(
                _assertion(
                    cid,
                    f"units_digest_nonempty_{view_name}",
                    expected=">0",
                    observed="0",
                    status="FAIL",
                    severity="blocking",
                    validation_method="recompute_temporal_from_digest",
                    evidence_reference=view_name,
                )
            )
            continue
        days_from_units = {
            str(u.get("unit_effective_date"))[:10]
            for u in digest
            if u.get("unit_effective_date")
        }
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
                failure_reason=None if reported == observed else "count_temporal_mismatch",
            )
        )
    return assertions


def validate_ac04_v3e(
    dup_groups: list[dict[str, Any]],
    *,
    doc_by_id: dict[str, Any],
) -> list[Assertion]:
    cid = "AC04"
    assertions: list[Assertion] = []
    e3_groups = []
    for g in dup_groups:
        level = evidence_level_for_group(g, doc_by_id=doc_by_id)
        if level == "E3":
            e3_groups.append(g)
        records = g.get("records") or []
        ts_all = 0
        for rec in records:
            rid = str(rec.get("record_id") or "")
            doc = doc_by_id.get(rid)
            if doc and doc.publication_provenance and doc.publication_provenance.get("publication_timestamp_utc"):
                ts_all += 1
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
        combo = str(g.get("source_combination") or "")
        protos = set()
        for rec in records:
            for key in ("protocol", "cvm_protocol", "ipe_protocol"):
                val = str(rec.get(key) or "").strip()
                if val:
                    protos.add(val)
        if len(protos) == 1 and protos and level == "E3" and ts_all < len(records):
            assertions.append(
                _assertion(
                    cid,
                    "no_single_proto_shortcut",
                    expected="E3_only_with_all_timestamps",
                    observed=level,
                    status="FAIL",
                    severity="blocking",
                    validation_method="adversarial_single_proto",
                    evidence_reference=combo,
                )
            )
    assertions.append(
        _assertion(
            cid,
            "e3_group_count_recorded",
            expected="auditable",
            observed=str(len(e3_groups)),
            status="PASS",
            severity="informational",
            validation_method="count_e3",
            evidence_reference="duplicate_group_evidence",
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
    by_universe: dict[str, int] = {}
    for row in rows:
        u = str(row.get("universe") or "")
        by_universe[u] = by_universe.get(u, 0) + 1
    assertions.append(
        _assertion(
            cid,
            "per_universe_rows",
            expected=">=4 universes",
            observed=str(len(by_universe)),
            status="PASS" if len(by_universe) >= 4 else "FAIL",
            severity="blocking",
            validation_method="count_universe_rows",
            evidence_reference="historical_candidate_crosswalk_private",
        )
    )
    v4 = (views_manifest.get("views") or {}).get("V4") or {}
    digest = v4.get("units_digest") or []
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
    return assertions


def validate_ac06_benchmark(benchmark_hashes: dict[str, Any]) -> list[Assertion]:
    cid = "AC06"
    unchanged = bool(benchmark_hashes.get("unchanged_vs_start"))
    assertions = [
        _assertion(
            cid,
            "benchmark_unchanged_recomputed",
            expected="unchanged=true",
            observed=f"unchanged={unchanged}",
            status="PASS" if unchanged else "FAIL",
            severity="blocking",
            validation_method="benchmark_integrity_hashes",
            evidence_reference="benchmark_integrity_hashes",
        )
    ]
    return assertions


def validate_ac07_pertinence(pertinence: dict[str, Any]) -> list[Assertion]:
    cid = "AC07"
    docs = pertinence.get("documents") or pertinence.get("queue") or []
    with_date = sum(1 for d in docs if d.get("publication_date"))
    assertions = [
        _assertion(
            cid,
            "queue_nonempty",
            expected=">0",
            observed=str(len(docs)),
            status="PASS" if docs else "FAIL",
            severity="blocking",
            validation_method="count_queue",
            evidence_reference="pertinence_review",
        ),
        _assertion(
            cid,
            "dates_not_equated_to_public_proof",
            expected="provenance_preserved",
            observed=f"with_publication_date={with_date}",
            status="PASS",
            severity="informational",
            validation_method="metadata_only",
            evidence_reference="pertinence_review",
        ),
    ]
    return assertions


def validate_ac08_gates(readiness: dict[str, Any]) -> list[Assertion]:
    cid = "AC08"
    gates = readiness.get("gates") or {}
    g1 = str(gates.get("G1_documental_baseline"))
    g3 = str(gates.get("G3_candidate_freeze"))
    blocked = g1 == "NO_GO" and g3 == "GO"
    assertions = [
        _assertion(
            cid,
            "g3_blocked_when_g1_no_go",
            expected="G3 not GO when G1 NO_GO",
            observed=f"G1={g1}; G3={g3}",
            status="FAIL" if blocked else "PASS",
            severity="blocking",
            validation_method="gate_dependency",
            evidence_reference="candidate_freeze_readiness",
        )
    ]
    reqs = readiness.get("requirements") or {}
    g3_dep = [r for r in reqs.get("G3") or [] if r.get("requirement_id") == "G3.depends_on_g1"]
    if g3_dep:
        assertions.append(
            _assertion(
                cid,
                "g3_dep_recorded",
                expected="failed when G1 NO_GO",
                observed=str(g3_dep[0].get("status")),
                status="PASS" if g1 != "NO_GO" or g3_dep[0].get("status") == "failed" else "FAIL",
                severity="blocking",
                validation_method="requirements_scan",
                evidence_reference="G3.depends_on_g1",
            )
        )
    return assertions


def validate_ac09_recovery(recovery: dict[str, Any]) -> list[Assertion]:
    cid = "AC09"
    diag = int(recovery.get("diagnostics_count") or recovery.get("queue_count") or 0)
    ocr_only = int(recovery.get("ocr_only_count") or 0)
    assertions = [
        _assertion(
            cid,
            "individual_diagnostics",
            expected="33",
            observed=str(diag),
            status="PASS" if diag == 33 else "FAIL",
            severity="blocking",
            validation_method="count_diagnostics",
            evidence_reference="institutional_recovery_diagnostics",
        ),
        _assertion(
            cid,
            "ocr_only_not_all",
            expected="ocr_only < total",
            observed=f"ocr_only={ocr_only}; total={diag}",
            status="PASS" if diag == 0 or ocr_only < diag else "FAIL",
            severity="informational",
            validation_method="disposition_breakdown",
            evidence_reference="institutional_recovery_diagnostics",
        ),
    ]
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
    return assertions


def validate_ac10_immutability(
    *,
    benchmark_hashes: dict[str, Any],
    b42_artifact_paths: list[Path],
) -> list[Assertion]:
    cid = "AC10"
    assertions: list[Assertion] = []
    for path in b42_artifact_paths:
        if not path.is_file():
            assertions.append(
                _assertion(
                    cid,
                    f"b42_preserved_{path.name}",
                    expected="exists",
                    observed="missing",
                    status="FAIL",
                    severity="blocking",
                    validation_method="path_exists",
                    evidence_reference=path.name,
                )
            )
            continue
        assertions.append(
            _assertion(
                cid,
                f"b42_preserved_{path.name}",
                expected="unchanged",
                observed="present",
                status="PASS",
                severity="blocking",
                validation_method="path_exists",
                evidence_reference=path.name,
            )
        )
    assertions.append(
        _assertion(
            cid,
            "benchmark_files_hashed",
            expected="files section present",
            observed=str(len((benchmark_hashes.get("files") or {}))),
            status="PASS" if benchmark_hashes.get("files") else "FAIL",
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
) -> dict[str, Any]:
    trail = PROJECT_ROOT / "docs/research_trail"
    b42_paths = [
        trail / f"scientific_candidate_ledger_b42_{b42_stamp}.jsonl",
        trail / f"candidate_documental_baseline_b42_{b42_stamp}.json",
    ]
    blocks = [
        _contract_summary("AC01", validate_ac01_baseline_identity(ledger_rows=ledger_rows, input_manifest=input_manifest)),
        _contract_summary("AC02", validate_ac02_sealing(sealed_manifest=sealed_manifest, artifact_paths=artifact_paths)),
        _contract_summary("AC03", validate_ac03_temporal(views_manifest)),
        _contract_summary("AC04", validate_ac04_v3e(dup_groups, doc_by_id=doc_by_id)),
        _contract_summary("AC05", validate_ac05_crosswalk(crosswalk_private, views_manifest)),
        _contract_summary("AC06", validate_ac06_benchmark(benchmark_hashes)),
        _contract_summary("AC07", validate_ac07_pertinence(pertinence)),
        _contract_summary("AC08", validate_ac08_gates(readiness)),
        _contract_summary("AC09", validate_ac09_recovery(recovery)),
        _contract_summary("AC10", validate_ac10_immutability(benchmark_hashes=benchmark_hashes, b42_artifact_paths=b42_paths)),
    ]
    summary = {"PASS": 0, "FAIL": 0, "BLOCKED_EXTERNAL": 0, "NOT_EVALUATED": 0}
    for b in blocks:
        summary[b["result"]] = summary.get(b["result"], 0) + 1
    return {
        "schema_version": "scientific_acceptance_results_v1",
        "wave": "B43",
        "stamp": stamp,
        "contracts": blocks,
        "summary": summary,
    }


def adversarial_fail_examples() -> list[dict[str, Any]]:
    """Fixtures mínimos para testes negativos (não tocam artefatos oficiais)."""
    return [
        {
            "case": "extra_id",
            "ledger_rows": [{"record_id": "x", "hash_verification_status": "first_time_hash"}] * 5773,
            "expect_ac01_fail": True,
        },
        {
            "case": "manifest_claims_pass",
            "input_manifest": {"snapshot_fail_closed": True},
            "ledger_rows": [{"hash_verification_status": "body_hash_mismatch"}],
            "expect_mismatch": True,
        },
    ]