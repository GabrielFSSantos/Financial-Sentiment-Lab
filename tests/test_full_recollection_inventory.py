"""Inventário exclusivo da recoleta full_recollection_b11."""

from modules.scrapers.recollection.inventory import (
    build_full_recollection_inventory,
    build_summary,
    campaign_source_keys,
)


def test_campaign_has_fourteen_sources() -> None:
    assert len(campaign_source_keys()) == 14


def test_build_inventory_has_all_source_slots() -> None:
    payload = build_full_recollection_inventory(backlog_path=None, exclude_running=False)
    assert payload["schema_version"] == "full_recollection_inventory_v1"
    assert len(payload["sources_expected"]) == 14
    assert len(payload["by_source"]) == 14
    summary = build_summary(payload)
    assert summary["schema_version"] == "full_recollection_inventory_summary_v1"
    assert "inventory_sha256" in summary