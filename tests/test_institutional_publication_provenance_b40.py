"""Proveniência temporal institucional B.40 — Z/UTC e dia civil."""

from __future__ import annotations

from modules.datasets.institutional_publication_provenance import (
    civil_dates_from_timestamp,
    infer_timezone_label,
    resolve_institutional_publication_provenance,
)
from datetime import datetime, timezone


def test_timestamp_z_sets_utc_timezone() -> None:
    meta = {"published_at_utc": "2022-05-08T02:30:00Z"}
    pub = resolve_institutional_publication_provenance(source="sabesp_ri", meta=meta)
    assert pub["publication_timezone"] == "UTC"
    assert pub["publication_date"] == "2022-05-08"


def test_offset_changes_local_day_not_utc_day() -> None:
    meta = {"published_at": "2022-05-07T22:00:00-03:00"}
    pub = resolve_institutional_publication_provenance(source="sabesp_ri", meta=meta)
    assert pub["publication_date"] == "2022-05-08"
    assert pub["publication_date_local"] == "2022-05-07"


def test_date_only_without_time_not_midnight_utc_guess() -> None:
    meta = {"delivery_date": "2022-05-24"}
    pub = resolve_institutional_publication_provenance(source="cvm_ipe", meta=meta)
    assert pub["publication_date"] == "2022-05-24"
    assert pub["publication_timestamp_utc"] is None
    assert pub["publication_status"] == "provisional"


def test_unknown_not_invented() -> None:
    meta = {"record_id": "x"}
    pub = resolve_institutional_publication_provenance(source="cvm_ipe", meta=meta)
    assert pub["publication_status"] == "unknown"


def test_infer_timezone_from_z_literal() -> None:
    parsed = datetime(2022, 1, 1, 12, 0, tzinfo=timezone.utc)
    assert infer_timezone_label(field_name="published_at", timestamp_raw="2022-01-01T12:00:00Z", parsed=parsed) == "UTC"


def test_civil_dates_naive() -> None:
    dt = datetime(2022, 5, 8, 3, 0)
    utc_day, local_day, _ = civil_dates_from_timestamp(dt)
    assert utc_day == "2022-05-08"
    assert local_day == "2022-05-08"