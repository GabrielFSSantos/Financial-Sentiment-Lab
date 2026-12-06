"""Proteção científica fail-closed."""

import hashlib
import json
from pathlib import Path

import pytest

from modules.datasets.benchmark_protection import (
    BenchmarkProtectionError,
    exclusion_reason,
    load_protection_manifest,
)


def _manifest(tmp_path: Path, *, ids: list[str]) -> Path:
    body = {
        "schema_version": "scientific_protection_v1",
        "counts_by_category": {"test": len(ids)},
        "excluded_record_id_sha256": [
            hashlib.sha256(i.encode()).hexdigest() for i in ids
        ],
        "excluded_url_sha256": [],
        "excluded_text_sha256": [],
    }
    body["content_sha256"] = hashlib.sha256(
        json.dumps(body, sort_keys=True).encode()
    ).hexdigest()
    p = tmp_path / "prot.json"
    p.write_text(json.dumps(body), encoding="utf-8")
    return p


def test_missing_manifest_fail_closed(tmp_path: Path) -> None:
    with pytest.raises(BenchmarkProtectionError):
        load_protection_manifest(tmp_path / "missing.json", required=True)


def test_official_id_excluded(tmp_path: Path) -> None:
    p = _manifest(tmp_path, ids=["g1_economia_official_test"])
    prot = load_protection_manifest(p, required=True)
    assert (
        exclusion_reason(protection=prot, record_id="g1_economia_official_test")
        == "excluded_record_id"
    )


def test_allowed_id_passes(tmp_path: Path) -> None:
    p = _manifest(tmp_path, ids=["protected_only"])
    prot = load_protection_manifest(p, required=True)
    assert exclusion_reason(protection=prot, record_id="safe_id") is None