"""Campos de data efetiva por unidade de visão (contrato B.43)."""

from __future__ import annotations

from typing import Any, Callable

from modules.datasets.institutional_publication_provenance import publication_day_for_views

POLICY_INVENTORY = "inventory_date"
POLICY_UTC_CIVIL = "utc_civil_from_timestamp_else_inventory_date"
POLICY_LOCAL_CIVIL = "local_civil_from_timestamp_else_inventory_date"
POLICY_DOCUMENTAL_V0 = "documental_csv_and_provenance_view"
POLICY_V4_HISTORICAL = "historical_universe_no_candidate_temporal_merge"


def attach_unit_effective_date(
    unit: dict[str, Any],
    *,
    unit_date_policy: str,
    effective_day: str | None,
    unit_date_source: str | None = None,
    unit_date_evidence_status: str | None = None,
) -> dict[str, Any]:
    """Enriquece unidade com contrato temporal explícito."""
    unit = dict(unit)
    day = (effective_day or "")[:10] if effective_day else None
    unit["unit_effective_date"] = day
    unit["unit_date_policy"] = unit_date_policy
    if unit_date_source:
        unit["unit_date_source"] = unit_date_source
    if unit_date_evidence_status:
        unit["unit_date_evidence_status"] = unit_date_evidence_status
    representative_inventory_date = unit.get("representative_publication_date")
    if representative_inventory_date:
        unit["representative_inventory_date"] = str(representative_inventory_date)[:10]
    rep_view = unit.get("representative_publication_day_view")
    if rep_view:
        unit["representative_publication_date_utc"] = str(rep_view)[:10]
    return unit


def effective_day_for_v2_inventory(unit: dict[str, Any]) -> str | None:
    raw = unit.get("representative_publication_date") or unit.get("representative_publication_day_view")
    return str(raw)[:10] if raw else None


def effective_day_for_v2norm(unit: dict[str, Any], *, day_policy: str) -> str | None:
    if unit.get("temporal_status") == "unknown_date":
        return None
    prov = unit.get("publication_provenance")
    if isinstance(prov, dict):
        day = publication_day_for_views(prov, policy=day_policy)
        if day:
            return day[:10]
    view = unit.get("representative_publication_day_view")
    if view:
        return str(view)[:10]
    inv = unit.get("representative_publication_date")
    return str(inv)[:10] if inv else None


def enrich_units(
    units: list[dict[str, Any]],
    *,
    unit_date_policy: str,
    day_resolver: Callable[[dict[str, Any]], str | None],
    unit_date_source: str = "view_builder",
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for u in units:
        eff = day_resolver(u)
        status = "known" if eff else "unknown"
        if u.get("temporal_status") == "unknown_date":
            status = "unknown"
        out.append(
            attach_unit_effective_date(
                u,
                unit_date_policy=unit_date_policy,
                effective_day=eff,
                unit_date_source=unit_date_source,
                unit_date_evidence_status=status,
            )
        )
    return out