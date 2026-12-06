"""Inventário benchmark v2."""

import json
from pathlib import Path

from modules.scrapers import PROJECT_ROOT
from modules.scrapers.benchmark.families import reconcile_cvm_ri_families
from modules.scrapers.benchmark.inventory import build_inventory


def test_cvm_ri_pairs_have_equal_text_hash() -> None:
    families = reconcile_cvm_ri_families()
    for pair in families["verified_audit_pairs"]:
        assert pair["text_hash_equal"] is True


def test_inventory_has_structural_not_complete_csv_only() -> None:
    sources = PROJECT_ROOT / "configs/campaigns/sabesp_expansao_2026/benchmark/inventory_sources.yaml"
    payload = build_inventory(
        sources_path=sources,
        exame_audit_path=None,
        previous_inventory_path=None,
        family_registry_path=None,
    )
    cvm = [r for r in payload["development"] if r["source"] == "cvm_ipe"]
    assert len(cvm) == 37
    partial = [r for r in cvm if "partial" in r["structural_extraction"]]
    assert len(partial) == 2
    assert all(r["structural_extraction"] != "complete_csv" for r in cvm)