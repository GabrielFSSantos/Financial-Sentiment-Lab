"""Fila documental institucional reconciliada — B.37."""

from __future__ import annotations

from modules.scrapers.recollection.institutional_recovery_queue import (
    build_institutional_recovery_payload,
    classify_institutional_disposition,
)


def test_nested_extraction_complete_is_already_valid() -> None:
    meta = {
        "record_id": "cvm_ipe_abc",
        "extraction": {
            "extraction_status": "complete",
            "raw_sha256": "a" * 64,
            "text_sha256": "b" * 64,
            "page_count": 3,
            "pages": [{"index": 0}, {"index": 1}, {"index": 2}],
        },
        "raw_sha256": "a" * 64,
        "text_sha256": "b" * 64,
    }
    disp = classify_institutional_disposition(source="cvm_ipe", meta=meta)
    assert disp == "already_valid"


def test_missing_fields_not_presumed_recovery_incomplete() -> None:
    meta = {"record_id": "cvm_ipe_empty", "protocol": "P1"}
    disp = classify_institutional_disposition(source="cvm_ipe", meta=meta)
    assert disp == "insufficient_evidence"


def test_build_payload_reconciles_duplicate_evidence(monkeypatch) -> None:
    from modules.scrapers.recollection import institutional_recovery_queue as irq

    shared = {
        "record_id": "cvm_ipe_dup",
        "stable_id": "ipe_stable",
        "protocol": "proto-1",
        "extraction": {"extraction_status": "partial"},
        "raw_sha256": "c" * 64,
    }

    def fake_cvm(**kwargs):
        return {"cvm_ipe_dup": [dict(shared, _sidecar_run_id="run_a"), dict(shared, _sidecar_run_id="run_b")]}

    monkeypatch.setattr(irq, "load_cvm_sidecar_index", fake_cvm)
    monkeypatch.setattr(irq, "load_ri_sidecar_index", lambda **kwargs: {})

    payload = build_institutional_recovery_payload(run_ids=None, prior_evidence_count=2482)
    recon = payload["reconciliation"]
    assert recon["evidence_observations"] == 2
    assert recon["identities_reconciled"] == 1
    assert recon["duplicate_evidence_rows"] == 1
    assert recon["prior_b36_evidence_entries"] == 2482