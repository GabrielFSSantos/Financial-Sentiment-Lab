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


def _manifest_v2(tmp_path: Path, *, ids: list[str], **extra: object) -> Path:
    body: dict = {
        "schema_version": "scientific_protection_v2",
        "campaign_id": "test",
        "scope": "test",
        "purpose": "fail_closed_development_exclusion",
        "counts_by_category": {"test": len(ids)},
        "excluded_for_development_record_id_sha256": [
            hashlib.sha256(i.encode()).hexdigest() for i in ids
        ],
        "excluded_record_id_sha256": [
            hashlib.sha256(i.encode()).hexdigest() for i in ids
        ],
        "excluded_for_development_url_sha256": [],
        "excluded_url_sha256": [],
        "excluded_for_development_text_sha256": [],
        "excluded_text_sha256": [],
        "excluded_for_development_family_id_sha256": [],
    }
    body.update(extra)
    body["content_sha256"] = hashlib.sha256(
        json.dumps(body, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()
    p = tmp_path / "prot.json"
    p.write_text(json.dumps(body), encoding="utf-8")
    return p


def test_missing_manifest_fail_closed(tmp_path: Path) -> None:
    with pytest.raises(BenchmarkProtectionError):
        load_protection_manifest(tmp_path / "missing.json", required=True)


def test_manifest_without_content_hash_rejected(tmp_path: Path) -> None:
    p = tmp_path / "bad.json"
    p.write_text(
        json.dumps(
            {
                "schema_version": "scientific_protection_v2",
                "campaign_id": "x",
                "scope": "x",
                "purpose": "fail_closed_development_exclusion",
                "counts_by_category": {"x": 1},
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(BenchmarkProtectionError):
        load_protection_manifest(p, required=True)


def test_official_id_excluded(tmp_path: Path) -> None:
    p = _manifest_v2(tmp_path, ids=["g1_economia_official_test"])
    prot = load_protection_manifest(p, required=True)
    assert (
        exclusion_reason(protection=prot, record_id="g1_economia_official_test")
        == "excluded_record_id"
    )


def test_id_not_in_old_pool_but_in_manifest_still_blocked(tmp_path: Path) -> None:
    """Documento ausente de seleção anterior, presente no universo integral."""
    new_id = "valor_newly_discovered_protected"
    p = _manifest_v2(tmp_path, ids=[new_id])
    prot = load_protection_manifest(p, required=True)
    assert exclusion_reason(protection=prot, record_id=new_id) == "excluded_record_id"


def test_family_hash_excluded(tmp_path: Path) -> None:
    fam = "fam_txt_abc"
    fh = hashlib.sha256(fam.encode()).hexdigest()
    p = _manifest_v2(tmp_path, ids=[], excluded_for_development_family_id_sha256=[fh])
    prot = load_protection_manifest(p, required=True)
    assert (
        exclusion_reason(protection=prot, record_id="", family_id=fam) == "excluded_family_id"
    )


def test_allowed_id_passes(tmp_path: Path) -> None:
    p = _manifest_v2(tmp_path, ids=["protected_only"])
    prot = load_protection_manifest(p, required=True)
    assert exclusion_reason(protection=prot, record_id="safe_id") is None