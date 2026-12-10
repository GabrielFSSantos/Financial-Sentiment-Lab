#!/usr/bin/env python3
"""Onda B.46 — OCR adaptativo, proveniência raw CSV e encerramento de engenharia."""

from __future__ import annotations

import argparse
import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from modules.datasets.benchmark_reference_readiness import (
    build_benchmark_reference_readiness,
    build_pertinence_review_readiness_b46,
    materialize_pertinence_authorized_private,
    materialize_pertinence_private_instrument,
)
from modules.datasets.candidate_freeze_readiness import evaluate_freeze_readiness
from modules.datasets.exposure_registry_validation import (
    audit_exposure_registry_wave_change,
    build_exposure_protection_summary_public,
    materialize_exposure_protection_report,
    validate_exposure_registry,
)
from modules.datasets.institutional_recovery_b44 import (
    build_recovery_diagnostics,
    build_recovery_execution,
    recovery_payload_for_acceptance,
)
from modules.datasets.pdf_runtime_validation import build_pdf_runtime_validation
from modules.datasets.protection_load import default_freshness_sources
from modules.datasets.scientific_acceptance import (
    build_acceptance_contracts_catalog,
    reproduce_against_b42_ledger,
    run_acceptance_validation,
)
from modules.datasets.scientific_candidate_ledger import build_eligible_inventory_index
from modules.datasets.scientific_corpus_views import (
    load_candidate_documents_from_inventory,
    load_pertinence_review_from_inventory,
    load_sidecar_indices_for_inventory,
)
from modules.datasets.scripts.run_scientific_consolidation_b41 import _B39_DUP, _B39_INV, _B39_STAMP
from modules.datasets.scripts.run_scientific_consolidation_b42 import (
    _formation_root,
    benchmark_integrity_hashes,
    build_historical_crosswalk,
)
from modules.datasets.source_artifact_provenance import (
    build_baseline_validation_b44,
    build_provenance_drift_report,
    build_source_artifact_provenance,
)
from modules.scrapers import PROJECT_ROOT

_TRAIL = PROJECT_ROOT / "docs/research_trail"
_TZ = ZoneInfo("America/Sao_Paulo")
_B42_STAMP = "20261210_082957"
_B43_STAMP = "20261210_090650"
_B44_STAMP = "20261210_100200"
_B45_STAMP = "20261210_104700"


def _stamp_now() -> str:
    return datetime.now(_TZ).strftime("%Y%m%d_%H%M%S")


def _load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _load_ledger_rows(path: Path) -> list[dict[str, Any]]:
    rows = []
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--date-stamp", default=None)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    stamp = args.date_stamp or _stamp_now()

    inv = _load_json(_B39_INV)
    dup_payload = _load_json(_B39_DUP)
    dup_groups = list(dup_payload.get("groups") or [])

    b43_ledger_path = _TRAIL / f"scientific_candidate_ledger_b43_{_B43_STAMP}.jsonl"
    if not b43_ledger_path.is_file():
        raise SystemExit(f"ledger B.43 ausente: {b43_ledger_path}")
    ledger_rows = _load_ledger_rows(b43_ledger_path)

    input_manifest = _load_json(_TRAIL / f"scientific_consolidation_input_manifest_b43_{_B43_STAMP}.json")
    views_manifest = _load_json(_TRAIL / f"scientific_corpus_views_manifest_b43_{_B43_STAMP}.json")
    sealed = _load_json(_TRAIL / f"candidate_documental_baseline_b43_{_B43_STAMP}.json")
    dup_evidence = _load_json(_TRAIL / f"duplicate_group_evidence_b43_{_B43_STAMP}.json")
    benchmark_hashes = _load_json(_TRAIL / f"benchmark_integrity_hashes_b43_{_B43_STAMP}.json")
    integrity_after = benchmark_integrity_hashes()
    benchmark_hashes["unchanged_vs_start"] = all(
        (benchmark_hashes.get("files") or {}).get(k, {}).get("sha256")
        == (integrity_after.get("files") or {}).get(k, {}).get("sha256")
        for k in (benchmark_hashes.get("files") or {})
        if (benchmark_hashes.get("files") or {}).get(k, {}).get("sha256")
    )

    cvm, ri = load_sidecar_indices_for_inventory(inv)
    documents = load_candidate_documents_from_inventory(inv, cvm_index=cvm, ri_index=ri)
    doc_by_id = {d.record_id: d for d in documents}
    crosswalk = build_historical_crosswalk(inv, documents=documents)

    formation = _formation_root()
    formation_reports = formation / "reports" if formation else PROJECT_ROOT / "docs/research_trail"
    private_crosswalk_path = formation_reports / f"historical_candidate_crosswalk_private_b43_{_B43_STAMP}.json"
    crosswalk_private = (
        _load_json(private_crosswalk_path) if private_crosswalk_path.is_file() else crosswalk
    )

    expected_ids = set(build_eligible_inventory_index(inv).keys())
    pertinence_rows = load_pertinence_review_from_inventory(inv)
    pertinence_private_manifest = materialize_pertinence_authorized_private(
        pertinence_rows, stamp=stamp, wave="B46"
    )
    pertinence = build_pertinence_review_readiness_b46(
        pertinence_rows, stamp=stamp, private_manifest=pertinence_private_manifest, wave="B46"
    )
    pertinence_private = materialize_pertinence_private_instrument(
        pertinence_rows, stamp=stamp, wave="B46"
    )

    pdf_runtime = build_pdf_runtime_validation(wave="B46", stamp=stamp)
    recovery_diag = build_recovery_diagnostics(
        wave="B46",
        attempt_recovery=True,
        pdf_runtime_validation=pdf_runtime,
    )
    recovery_exec = build_recovery_execution(recovery_diag, wave="B46")
    recovery_accept = recovery_payload_for_acceptance(recovery_diag, recovery_exec)

    provenance = build_source_artifact_provenance(inv, stamp=stamp, wave="B46")
    provenance_drift = build_provenance_drift_report(
        inv, cvm_index=cvm, ri_index=ri, stamp=stamp, wave="B46"
    )
    b43_source_manifest_path = _TRAIL / f"source_artifact_hash_manifest_b43_{_B43_STAMP}.json"
    source_for_sealing = (
        _load_json(b43_source_manifest_path) if b43_source_manifest_path.is_file() else provenance
    )
    b42_ledger = _TRAIL / f"scientific_candidate_ledger_b42_{_B42_STAMP}.jsonl"
    reproduction = reproduce_against_b42_ledger(inv, b42_ledger)
    baseline_validation = build_baseline_validation_b44(stamp=stamp, reproduction=reproduction, wave="B46")

    sources = default_freshness_sources()
    sampling_manifest = sources.sampling_manifest if sources else None
    exposure_path = sources.exposure_registry if sources else None
    candidate_ids = frozenset(r.get("record_id") for r in ledger_rows if r.get("record_id"))
    if sampling_manifest and sampling_manifest.is_file():
        os.environ["FSL_OFFICIAL_MANIFEST"] = str(sampling_manifest.resolve())
    exposure_validation = validate_exposure_registry(
        exposure_path or Path("/nonexistent"),
        strict=True,
        expected_manifest_path=sampling_manifest,
        candidate_ids=candidate_ids,
    )
    b45_exposure_path = formation_reports / f"exposure_protection_from_registry_b45_{_B45_STAMP}.json"
    prior_validation = None
    if b45_exposure_path.is_file():
        prior_payload = _load_json(b45_exposure_path)
        prior_validation = (prior_payload.get("validation_summary") or {}) | {
            "registry_file_exists": prior_payload.get("registry_available"),
            "confirmatory_independence_ready": prior_payload.get("registry_validated"),
        }
    exposure_wave_audit = audit_exposure_registry_wave_change(
        prior_validation=prior_validation,
        current_validation=exposure_validation,
        prior_wave="B45",
        current_wave="B46",
    )
    dup_map_path = formation_reports / f"exposure_duplicate_protection_map_b43_{_B43_STAMP}.json"
    dup_map = _load_json(dup_map_path) if dup_map_path.is_file() else None
    exposure_report = materialize_exposure_protection_report(
        exposure_validation, duplicate_map=dup_map, wave="B46"
    )
    exposure_summary_public = build_exposure_protection_summary_public(
        exposure_validation, wave="B46", stamp=stamp, wave_audit=exposure_wave_audit
    )

    ledger_full = {
        "row_count": len(ledger_rows),
        "fail_closed": not any(
            str(r.get("hash_verification_status")) in {"body_hash_mismatch", "materialization_failed"}
            for r in ledger_rows
        ),
        "hash_verification_counts": {},
    }
    readiness = evaluate_freeze_readiness(
        ledger=ledger_full,
        input_manifest=input_manifest,
        crosswalk_summary=crosswalk,
        views_manifest=views_manifest,
        duplicate_evidence=dup_evidence,
        benchmark_unchanged=bool(benchmark_hashes.get("unchanged_vs_start")),
        ocr_functional=bool(recovery_diag.get("ocr_runtime_functional")),
        exposure_registry_available=bool(exposure_validation.get("registry_file_exists")),
        exposure_duplicate_map_available=bool((dup_map or {}).get("relations")),
        exposure_validation=exposure_validation,
        acceptance_results=None,
        wave="B46",
    )

    artifact_paths = {
        "inventory": _B39_INV,
        "ledger": b43_ledger_path,
        "views": _TRAIL / f"scientific_corpus_views_manifest_b43_{_B43_STAMP}.json",
    }
    acceptance = run_acceptance_validation(
        stamp=stamp,
        ledger_rows=ledger_rows,
        input_manifest=input_manifest,
        sealed_manifest=sealed,
        artifact_paths=artifact_paths,
        views_manifest=views_manifest,
        dup_groups=dup_groups,
        doc_by_id=doc_by_id,
        crosswalk_private=crosswalk_private,
        benchmark_hashes=benchmark_hashes,
        pertinence=pertinence,
        readiness=readiness,
        recovery=recovery_accept,
        wave="B46",
        source_artifact_manifest=source_for_sealing,
        duplicate_evidence=dup_evidence,
        exposure_validation=exposure_validation,
        expected_candidate_ids=expected_ids,
    )
    readiness = evaluate_freeze_readiness(
        ledger=ledger_full,
        input_manifest=input_manifest,
        crosswalk_summary=crosswalk,
        views_manifest=views_manifest,
        duplicate_evidence=dup_evidence,
        benchmark_unchanged=bool(benchmark_hashes.get("unchanged_vs_start")),
        ocr_functional=bool(recovery_diag.get("ocr_runtime_functional")),
        exposure_registry_available=bool(exposure_validation.get("registry_file_exists")),
        exposure_duplicate_map_available=bool((dup_map or {}).get("relations")),
        exposure_validation=exposure_validation,
        acceptance_results=acceptance,
        wave="B46",
    )

    benchmark_md = build_benchmark_reference_readiness(inv, crosswalk_private, stamp=stamp, wave="B46")
    contracts = build_acceptance_contracts_catalog()
    contracts["stamp"] = stamp
    contracts["wave"] = "B46"

    if args.dry_run:
        print(
            json.dumps(
                {
                    "stamp": stamp,
                    "acceptance_summary": acceptance.get("summary"),
                    "pdf_resolved": recovery_diag.get("pdf_resolved_current_bytes_count"),
                    "ocr_functional": recovery_diag.get("ocr_runtime_functional"),
                },
                indent=2,
            )
        )
        return 0

    outputs: dict[str, Any] = {
        f"b46_acceptance_results_{stamp}.json": acceptance,
        f"b46_acceptance_contracts_{stamp}.json": contracts,
        f"pdf_runtime_validation_b46_{stamp}.json": pdf_runtime,
        f"source_artifact_provenance_b46_{stamp}.json": provenance,
        f"source_artifact_provenance_drift_b46_{stamp}.json": provenance_drift,
        f"baseline_validation_b46_{stamp}.json": baseline_validation,
        f"institutional_recovery_diagnostics_b46_{stamp}.json": recovery_diag,
        f"institutional_recovery_execution_b46_{stamp}.json": recovery_exec,
        f"pertinence_review_readiness_b46_{stamp}.json": pertinence,
        f"candidate_freeze_readiness_b46_{stamp}.json": readiness,
        f"exposure_protection_summary_b46_{stamp}.json": exposure_summary_public,
    }
    for name, payload in outputs.items():
        path = _TRAIL / name
        if path.exists():
            raise SystemExit(f"refusing to overwrite: {path}")
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    reconciliation_md = _TRAIL / f"b46_acceptance_reconciliation_{stamp}.md"
    reconciliation_md.write_text(
        "\n".join(
            [
                "# Reconciliação B.45 → B.46",
                "",
                f"B.45: `{_B45_STAMP}` · B.46: `{stamp}`",
                "",
                f"- PASS: {acceptance['summary'].get('PASS')}",
                f"- FAIL: {acceptance['summary'].get('FAIL')}",
                f"- PDFs resolvidos (bytes atuais): {recovery_diag.get('pdf_resolved_current_bytes_count')}",
                f"- OCR funcional: {recovery_diag.get('ocr_runtime_functional')}",
                "",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    benchmark_path = _TRAIL / f"benchmark_reference_readiness_b46_{stamp}.md"
    benchmark_path.write_text(
        "\n".join(
            [
                "# Prontidão referência humana (B.46)",
                "",
                f"Stamp: `{stamp}`",
                "",
                json.dumps(benchmark_md.get("campaign_annotation_state"), indent=2),
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    formation_reports.mkdir(parents=True, exist_ok=True)
    (formation_reports / f"exposure_protection_from_registry_b46_{stamp}.json").write_text(
        json.dumps(exposure_report, indent=2) + "\n", encoding="utf-8"
    )
    (formation_reports / f"benchmark_reference_readiness_private_b46_{stamp}.json").write_text(
        json.dumps(benchmark_md, indent=2) + "\n", encoding="utf-8"
    )
    (formation_reports / f"pertinence_review_instrument_private_b46_{stamp}.json").write_text(
        json.dumps(pertinence_private, indent=2) + "\n", encoding="utf-8"
    )
    (formation_reports / f"exposure_registry_wave_audit_b46_{stamp}.json").write_text(
        json.dumps(exposure_wave_audit, indent=2) + "\n", encoding="utf-8"
    )

    print(json.dumps({"stamp": stamp, "acceptance": acceptance["summary"], "outputs": list(outputs)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())