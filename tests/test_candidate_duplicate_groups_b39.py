"""Artefato de duplicatas — somente metadados (B.39 §43)."""

from __future__ import annotations

import json

from modules.scrapers.benchmark.cvm_sidecar_evidence import text_sha256_from_body
from modules.scrapers.scripts.audit_candidate_duplicate_groups import (
    _FORBIDDEN_SERIALIZED_KEYS,
    _metadata_record,
)


def test_metadata_record_excludes_body_fields() -> None:
    row = {
        "record_id": "x1",
        "source": "valor",
        "noticia": "corpo longo " * 100,
        "titulo": "Título",
        "data": "2024-01-01",
        "url": "https://example.test/a",
    }
    meta = _metadata_record(row)
    assert "noticia" not in meta
    assert meta["body_sha256"] == text_sha256_from_body(row["noticia"])
    assert meta["body_length"] == len(row["noticia"])


def test_serialized_group_payload_has_no_body_keys() -> None:
    groups = [
        {
            "text_sha256": "a" * 64,
            "group_size": 2,
            "excess_count": 1,
            "source_combination": "cvm_ipe+sabesp_ri",
            "records": [
                _metadata_record({"record_id": "r1", "noticia": "same", "source": "cvm_ipe"}),
                _metadata_record({"record_id": "r2", "noticia": "same", "source": "sabesp_ri"}),
            ],
        }
    ]
    payload = {"schema_version": "candidate_duplicate_groups_v2", "groups": groups}
    raw = json.dumps(payload, ensure_ascii=False)
    for key in _FORBIDDEN_SERIALIZED_KEYS:
        assert f'"{key}"' not in raw