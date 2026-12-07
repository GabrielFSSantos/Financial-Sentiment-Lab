"""Atestação de freshness da proteção científica."""

import json

import pytest

from modules.datasets.benchmark_protection import BenchmarkProtectionError, load_protection_manifest
from modules.datasets.protection_load import validate_protection_freshness_attestation
from modules.scrapers import PROJECT_ROOT


def test_attestation_rejects_wrong_manifest_hash(tmp_path) -> None:
    manifest_path = (
        PROJECT_ROOT
        / "configs/campaigns/sabesp_expansao_2026/benchmark/scientific_protection_manifest.json"
    )
    prot = load_protection_manifest(manifest_path, required=True)
    bad = tmp_path / "bad_attestation.json"
    bad.write_text(
        json.dumps(
            {
                "schema_version": "protection_freshness_attestation_v1",
                "protection_manifest_sha256": "0" * 64,
                "campaign_id": prot.raw.get("campaign_id"),
                "validation_result": "ok",
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(BenchmarkProtectionError, match="manifesto"):
        validate_protection_freshness_attestation(
            bad, manifest_path=manifest_path, prot=prot
        )