"""Proveniência temporal institucional — parsing explícito (Z/UTC, offsets, dia civil)."""

from __future__ import annotations

import re
from datetime import date, datetime, timezone
from typing import Any, Mapping
from zoneinfo import ZoneInfo

_BR = ZoneInfo("America/Sao_Paulo")
_ISO_DATE = re.compile(r"^(\d{4}-\d{2}-\d{2})")


def _parse_timestamp(value: str) -> datetime | None:
    raw = (value or "").strip()
    if not raw:
        return None
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        return datetime.fromisoformat(raw)
    except ValueError:
        return None


def infer_timezone_label(
    *,
    field_name: str,
    timestamp_raw: str,
    parsed: datetime | None,
) -> str | None:
    fn = (field_name or "").lower()
    ts = (timestamp_raw or "").lower()
    if "utc" in fn or ts.endswith("z") or "+00:00" in ts:
        return "UTC"
    if parsed is not None and parsed.tzinfo is not None:
        return str(parsed.tzinfo)
    return None


def civil_dates_from_timestamp(
    dt: datetime,
    *,
    local_zone: ZoneInfo = _BR,
) -> tuple[str, str, str | None]:
    """Retorna (date_utc, date_local, timestamp_utc_iso).

    Timestamps ingênuos não recebem offset UTC inventado — ``timestamp_utc_iso`` fica ``None``.
    """
    if dt.tzinfo is None:
        day = dt.date().isoformat()
        return day, day, None
    utc = dt.astimezone(timezone.utc)
    local = dt.astimezone(local_zone)
    return utc.date().isoformat(), local.date().isoformat(), utc.isoformat()


def resolve_institutional_publication_provenance(
    *,
    source: str,
    meta: Mapping[str, Any],
) -> dict[str, Any]:
    """Vincula data pública apenas com evidência explícita; normaliza timestamps com Z."""
    if meta.get("publication_date") and not meta.get("publication_timestamp"):
        pub_day = str(meta.get("publication_date"))[:10]
        if _ISO_DATE.match(pub_day):
            return {
                "publication_date": pub_day,
                "publication_date_local": pub_day,
                "publication_timestamp": None,
                "publication_timestamp_utc": None,
                "publication_timezone": meta.get("publication_timezone"),
                "publication_date_source": meta.get("publication_date_source")
                or "sidecar_publication_date",
                "publication_evidence": meta.get("publication_evidence"),
                "publication_status": meta.get("publication_status") or "proven",
                "publication_precision": "day",
                "temporal_resolution_status": "inventory_date_only",
            }

    if meta.get("publication_timestamp"):
        parsed = _parse_timestamp(str(meta.get("publication_timestamp")))
        if parsed is not None:
            utc_day, local_day, utc_iso = civil_dates_from_timestamp(parsed)
            tz_label = infer_timezone_label(
                field_name="publication_timestamp",
                timestamp_raw=str(meta.get("publication_timestamp")),
                parsed=parsed,
            )
            naive = parsed.tzinfo is None
            return {
                "publication_date": utc_day,
                "publication_date_local": local_day,
                "publication_timestamp": str(meta.get("publication_timestamp")),
                "publication_timestamp_utc": utc_iso,
                "publication_timezone": tz_label,
                "publication_date_source": meta.get("publication_date_source")
                or "sidecar_publication_timestamp",
                "publication_evidence": meta.get("publication_evidence") or "publication_timestamp",
                "publication_status": "provisional" if naive else (meta.get("publication_status") or "proven"),
                "publication_precision": "instant",
                "temporal_resolution_status": "timestamp_naive_no_tz"
                if naive
                else "timestamp_normalized",
            }

    if source == "cvm_ipe":
        delivery = str(meta.get("delivery_date") or "").strip()
        if len(delivery) >= 10 and _ISO_DATE.match(delivery[:10]):
            return {
                "publication_date": delivery[:10],
                "publication_date_local": delivery[:10],
                "publication_timestamp": None,
                "publication_timestamp_utc": None,
                "publication_timezone": None,
                "publication_date_source": "cvm_sidecar_delivery_date",
                "publication_evidence": "delivery_date",
                "publication_status": "provisional",
                "publication_precision": "day",
                "temporal_resolution_status": "delivery_date_not_public_proof",
            }

    if source == "sabesp_ri":
        for field in ("published_at_utc", "published_at"):
            published = str(meta.get(field) or "").strip()
            if not published:
                continue
            parsed = _parse_timestamp(published)
            if parsed is not None:
                utc_day, local_day, utc_iso = civil_dates_from_timestamp(parsed)
                tz_label = infer_timezone_label(
                    field_name=field,
                    timestamp_raw=published,
                    parsed=parsed,
                )
                return {
                    "publication_date": utc_day,
                    "publication_date_local": local_day,
                    "publication_timestamp": published,
                    "publication_timestamp_utc": utc_iso,
                    "publication_timezone": tz_label or "UTC",
                    "publication_date_source": "sabesp_ri_api_published_at",
                    "publication_evidence": field,
                    "publication_status": "proven",
                    "publication_precision": "instant",
                    "temporal_resolution_status": "timestamp_normalized",
                }
            day = published[:10]
            if _ISO_DATE.match(day):
                return {
                    "publication_date": day,
                    "publication_date_local": day,
                    "publication_timestamp": published,
                    "publication_timestamp_utc": None,
                    "publication_timezone": infer_timezone_label(
                        field_name=field, timestamp_raw=published, parsed=None
                    ),
                    "publication_date_source": "sabesp_ri_api_published_at",
                    "publication_evidence": field,
                    "publication_status": "proven",
                    "publication_precision": "day",
                    "temporal_resolution_status": "date_prefix_unverified_tz",
                }

    csv_data = str(meta.get("csv_data") or "").strip()
    if csv_data and len(csv_data) >= 10 and _ISO_DATE.match(csv_data[:10]):
        return {
            "publication_date": csv_data[:10],
            "publication_date_local": csv_data[:10],
            "publication_timestamp": None,
            "publication_timestamp_utc": None,
            "publication_timezone": None,
            "publication_date_source": "csv_data_field",
            "publication_evidence": "csv_data",
            "publication_status": "proven",
            "publication_precision": "day",
            "temporal_resolution_status": "csv_data",
        }

    return {
        "publication_date": None,
        "publication_date_local": None,
        "publication_timestamp": None,
        "publication_timestamp_utc": None,
        "publication_timezone": None,
        "publication_date_source": None,
        "publication_evidence": None,
        "publication_status": "unknown",
        "publication_precision": "unknown",
        "temporal_resolution_status": "insufficient_temporal_evidence",
    }


def publication_day_for_views(
    provenance: Mapping[str, Any],
    *,
    policy: str = "utc_civil_from_timestamp_else_inventory",
) -> str | None:
    """Dia público para visões V2/V3 — prefere local quando policy=local_civil."""
    status = str(provenance.get("publication_status") or "")
    if status == "unknown":
        return None
    if policy == "local_civil":
        local = provenance.get("publication_date_local")
        if local:
            return str(local)[:10]
    day = provenance.get("publication_date")
    return str(day)[:10] if day else None