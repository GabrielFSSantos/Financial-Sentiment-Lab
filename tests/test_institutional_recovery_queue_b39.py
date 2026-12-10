"""Fila institucional B.39 — quarentena, datas, reconciliação (11 cenários §11)."""

from __future__ import annotations

from modules.scrapers.recollection.institutional_recovery_queue import (
    _resolve_publication_provenance,
    build_institutional_recovery_payload,
    build_quarantine_reconciliation_records,
    classify_institutional_disposition,
)


def test_b39_partial_quarantine_not_scientific_exclusion() -> None:
    meta = {"quarantine": True, "raw_sha256": "a" * 64, "extraction": {"extraction_status": "partial"}}
    assert classify_institutional_disposition(source="cvm_ipe", meta=meta) == "recoverable_parsing"


def test_b39_ocr_pending_quarantine_recoverable() -> None:
    meta = {"quarantine": True, "raw_sha256": "b" * 64, "extraction": {"extraction_status": "ocr_pending"}}
    assert classify_institutional_disposition(source="cvm_ipe", meta=meta) == "recoverable_ocr"


def test_b39_scientific_exclusion_needs_compatible_reason() -> None:
    meta = {"quarantine": True, "extraction": {"extraction_status": "partial"}}
    assert classify_institutional_disposition(source="cvm_ipe", meta=meta) != "scientifically_excluded"


def test_b39_successor_complete_not_actionable(monkeypatch) -> None:
    from modules.scrapers.recollection import institutional_recovery_queue as irq

    complete = {
        "record_id": "cvm_ipe_ok",
        "protocol": "P1",
        "extraction": {"extraction_status": "complete"},
        "raw_sha256": "c" * 64,
        "text_sha256": "d" * 64,
        "_sidecar_run_id": "run1",
    }
    monkeypatch.setattr(irq, "load_cvm_sidecar_index", lambda **k: {"cvm_ipe_ok": [complete]})
    monkeypatch.setattr(irq, "load_cvm_quarantine_recoverable_index", lambda **k: {})
    monkeypatch.setattr(irq, "load_ri_sidecar_index", lambda **k: {})
    payload = build_institutional_recovery_payload(run_ids=None)
    actionable = payload["actionable_documents"]
    assert all(r.get("record_id") != "cvm_ipe_ok" for r in actionable)


def test_b39_quarantine_and_normal_same_identity_reconciled(monkeypatch) -> None:
    from modules.scrapers.recollection import institutional_recovery_queue as irq

    shared_proto = "014443IPE240520220204470508-28"
    q = {
        "record_id": "quarantine_ipe_x",
        "protocol": shared_proto,
        "quarantine": True,
        "url": "https://example.test/?numProtocolo=984465",
        "extraction": {"extraction_status": "partial"},
        "raw_sha256": "e" * 64,
        "_sidecar_run_id": "run_q",
    }
    monkeypatch.setattr(irq, "load_cvm_sidecar_index", lambda **k: {})
    monkeypatch.setattr(irq, "load_cvm_quarantine_recoverable_index", lambda **k: {"quarantine_ipe_x": [q]})
    monkeypatch.setattr(irq, "load_ri_sidecar_index", lambda **k: {})
    payload = build_institutional_recovery_payload(run_ids=None)
    assert payload["reconciliation"]["identities_reconciled"] == 1
    assert payload["reconciled_identities"][0].get("duplicate_evidence_count", 0) == 0


def test_b39_distinct_protocol_versions_not_collapsed(monkeypatch) -> None:
    from modules.scrapers.recollection import institutional_recovery_queue as irq

    a = {
        "record_id": "cvm_a",
        "protocol": "proto-v1",
        "url": "https://x.test/?numProtocolo=1",
        "extraction": {"extraction_status": "partial"},
        "_sidecar_run_id": "r1",
    }
    b = {
        "record_id": "cvm_b",
        "protocol": "proto-v2",
        "url": "https://x.test/?numProtocolo=2",
        "extraction": {"extraction_status": "partial"},
        "_sidecar_run_id": "r1",
    }
    monkeypatch.setattr(irq, "load_cvm_sidecar_index", lambda **k: {"cvm_a": [a], "cvm_b": [b]})
    monkeypatch.setattr(irq, "load_cvm_quarantine_recoverable_index", lambda **k: {})
    monkeypatch.setattr(irq, "load_ri_sidecar_index", lambda **k: {})
    payload = build_institutional_recovery_payload(run_ids=None)
    assert payload["reconciliation"]["identities_reconciled"] == 2


def test_b39_disposition_conflict_preserved(monkeypatch) -> None:
    from modules.scrapers.recollection import institutional_recovery_queue as irq

    base = {
        "record_id": "cvm_dup",
        "stable_id": "ipe_stable",
        "protocol": "proto-1",
        "extraction": {"extraction_status": "partial"},
        "raw_sha256": "f" * 64,
    }
    monkeypatch.setattr(
        irq,
        "load_cvm_sidecar_index",
        lambda **k: {
            "cvm_dup": [
                dict(base, _sidecar_run_id="r1", extraction={"extraction_status": "complete"}, text_sha256="1" * 64),
                dict(base, _sidecar_run_id="r2", extraction={"extraction_status": "partial"}),
            ]
        },
    )
    monkeypatch.setattr(irq, "load_cvm_quarantine_recoverable_index", lambda **k: {})
    monkeypatch.setattr(irq, "load_ri_sidecar_index", lambda **k: {})
    payload = build_institutional_recovery_payload(run_ids=None)
    merged = next(r for r in payload["reconciled_identities"] if r.get("stable_id") == "ipe_stable")
    assert merged.get("disposition_conflict") is True


def test_b39_publication_date_from_delivery_evidence() -> None:
    meta = {"delivery_date": "2022-05-24", "record_id": "cvm_ipe_x"}
    pub = _resolve_publication_provenance(source="cvm_ipe", meta=meta)
    assert pub["publication_date"] == "2022-05-24"
    assert pub["publication_date_source"] == "cvm_sidecar_delivery_date"


def test_b39_unknown_publication_not_invented() -> None:
    meta = {"record_id": "cvm_ipe_y", "protocol": "014443IPE0101202201"}
    pub = _resolve_publication_provenance(source="cvm_ipe", meta=meta)
    assert pub["publication_date"] is None
    assert pub["publication_status"] == "unknown"


def test_b39_cvm_and_ri_sources_in_payload(monkeypatch) -> None:
    from modules.scrapers.recollection import institutional_recovery_queue as irq

    monkeypatch.setattr(
        irq,
        "load_cvm_sidecar_index",
        lambda **k: {
            "cvm_1": [{"record_id": "cvm_1", "extraction": {"extraction_status": "complete"}, "_sidecar_run_id": "r"}]
        },
    )
    monkeypatch.setattr(irq, "load_cvm_quarantine_recoverable_index", lambda **k: {})
    monkeypatch.setattr(
        irq,
        "load_ri_sidecar_index",
        lambda **k: {
            "ri_1": {
                "record_id": "ri_1",
                "extraction": {"extraction_status": "complete"},
                "published_at_utc": "2024-01-15T00:00:00+00:00",
                "_sidecar_run_id": "r",
            }
        },
    )
    payload = build_institutional_recovery_payload(run_ids=None)
    sources = {r.get("source") for r in payload["reconciled_identities"]}
    assert sources == {"cvm_ipe", "sabesp_ri"}


def test_b39_all_sidecars_none_passes_through(monkeypatch) -> None:
    from modules.scrapers.recollection import institutional_recovery_queue as irq

    seen: list = []

    def fake_cvm(**kwargs):
        seen.append(kwargs.get("run_ids"))
        return {}

    monkeypatch.setattr(irq, "load_cvm_sidecar_index", fake_cvm)
    monkeypatch.setattr(irq, "load_cvm_quarantine_recoverable_index", lambda **k: {})
    monkeypatch.setattr(irq, "load_ri_sidecar_index", lambda **k: {})
    build_institutional_recovery_payload(run_ids=None)
    assert seen == [None]


def test_b39_quarantine_reconciliation_list() -> None:
    identities = [
        {
            "record_id": "quarantine_x",
            "quarantine_flag": True,
            "extraction_status": "partial",
            "current_disposition": "recoverable_parsing",
        },
        {"record_id": "cvm_ok", "quarantine_flag": False, "current_disposition": "already_valid"},
    ]
    rows = build_quarantine_reconciliation_records(identities)
    assert len(rows) == 1
    assert rows[0]["record_id"] == "quarantine_x"