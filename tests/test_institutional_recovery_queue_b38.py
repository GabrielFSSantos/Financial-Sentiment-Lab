"""Fila documental institucional reconciliada — B.38 (CVM list vs RI dict, quarentena, all-sidecars)."""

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


def test_quarantine_partial_is_recoverable_not_scientific_exclusion() -> None:
    meta = {
        "record_id": "quarantine_ipe_x",
        "quarantine": True,
        "raw_sha256": "f" * 64,
        "extraction": {"extraction_status": "partial"},
    }
    disp = classify_institutional_disposition(source="cvm_ipe", meta=meta)
    assert disp == "recoverable_parsing"


def test_scientific_exclusion_requires_explicit_reason() -> None:
    meta = {
        "record_id": "quarantine_ipe_y",
        "quarantine": True,
        "scientifically_excluded": True,
        "scientific_exclusion_reason": "confirmed_irrelevant_subject",
        "extraction": {"extraction_status": "partial"},
    }
    disp = classify_institutional_disposition(source="cvm_ipe", meta=meta)
    assert disp == "scientifically_excluded"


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
    monkeypatch.setattr(irq, "load_cvm_quarantine_recoverable_index", lambda **kwargs: {})
    monkeypatch.setattr(irq, "load_ri_sidecar_index", lambda **kwargs: {})

    payload = build_institutional_recovery_payload(run_ids=None, prior_evidence_count=2482)
    recon = payload["reconciliation"]
    assert recon["evidence_observations"] == 2
    assert recon["identities_reconciled"] == 1
    assert recon["duplicate_evidence_rows"] == 1


def test_build_payload_includes_sabesp_ri_dict_index(monkeypatch) -> None:
    from modules.scrapers.recollection import institutional_recovery_queue as irq

    ri_meta = {
        "record_id": "ri_doc_1",
        "url": "https://ri.sabesp.com.br/doc.pdf",
        "extraction": {"extraction_status": "complete"},
        "text_sha256": "d" * 64,
        "_sidecar_run_id": "run_ri_a",
    }

    monkeypatch.setattr(irq, "load_cvm_sidecar_index", lambda **kwargs: {})
    monkeypatch.setattr(irq, "load_cvm_quarantine_recoverable_index", lambda **kwargs: {})
    monkeypatch.setattr(
        irq,
        "load_ri_sidecar_index",
        lambda **kwargs: {"ri_doc_1": dict(ri_meta)},
    )

    payload = build_institutional_recovery_payload(run_ids=None)
    sources = {row.get("source") for row in payload["evidence_inventory"]}
    assert "sabesp_ri" in sources
    assert payload["reconciliation"]["ri_identities"] == 1


def test_all_sidecars_run_ids_none_not_filtered(monkeypatch) -> None:
    from modules.scrapers.recollection import institutional_recovery_queue as irq

    seen_run_ids: list[str | None] = []

    def fake_ri(**kwargs):
        seen_run_ids.append(kwargs.get("run_ids"))
        return {
            "ri_doc_2": {
                "record_id": "ri_doc_2",
                "_sidecar_run_id": "any_run",
                "extraction": {"extraction_status": "partial"},
                "url": "https://example.test/x",
            }
        }

    monkeypatch.setattr(irq, "load_cvm_sidecar_index", lambda **kwargs: {})
    monkeypatch.setattr(irq, "load_cvm_quarantine_recoverable_index", lambda **kwargs: {})
    monkeypatch.setattr(irq, "load_ri_sidecar_index", fake_ri)

    build_institutional_recovery_payload(run_ids=None)
    assert seen_run_ids == [None]