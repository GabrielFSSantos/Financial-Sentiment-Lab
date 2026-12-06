"""Proteção científica para seleção e benchmark (fail-closed)."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from modules.scrapers.schema.csv import normalize_url

SUPPORTED_SCHEMA = frozenset({"scientific_protection_v1"})


class BenchmarkProtectionError(RuntimeError):
    pass


def _sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class ProtectionManifest:
    path: Path
    schema_version: str
    manifest_sha256: str
    excluded_record_id_sha256: frozenset[str]
    excluded_url_sha256: frozenset[str]
    excluded_text_sha256: frozenset[str]
    counts_by_category: dict[str, int]
    raw: dict[str, Any]


def load_protection_manifest(path: Path, *, required: bool = True) -> ProtectionManifest:
    if not path.is_file():
        if required:
            raise BenchmarkProtectionError(
                f"Manifesto de proteção obrigatório ausente: {path}"
            )
        return ProtectionManifest(
            path=path,
            schema_version="",
            manifest_sha256="",
            excluded_record_id_sha256=frozenset(),
            excluded_url_sha256=frozenset(),
            excluded_text_sha256=frozenset(),
            counts_by_category={},
            raw={},
        )
    payload = json.loads(path.read_text(encoding="utf-8"))
    version = str(payload.get("schema_version", ""))
    if version not in SUPPORTED_SCHEMA:
        raise BenchmarkProtectionError(f"schema_version não suportado: {version}")
    copy = dict(payload)
    expected = str(copy.pop("content_sha256", "")).strip().lower()
    if expected:
        digest = hashlib.sha256(
            json.dumps(copy, sort_keys=True, ensure_ascii=False).encode("utf-8")
        ).hexdigest()
        if digest != expected:
            raise BenchmarkProtectionError("content_sha256 do manifesto de proteção diverge")
    if not payload.get("counts_by_category"):
        raise BenchmarkProtectionError("counts_by_category obrigatório (fail-closed)")
    return ProtectionManifest(
        path=path,
        schema_version=version,
        manifest_sha256=str(payload.get("manifest_sha256", "")),
        excluded_record_id_sha256=frozenset(payload.get("excluded_record_id_sha256") or []),
        excluded_url_sha256=frozenset(payload.get("excluded_url_sha256") or []),
        excluded_text_sha256=frozenset(payload.get("excluded_text_sha256") or []),
        counts_by_category=dict(payload.get("counts_by_category") or {}),
        raw=payload,
    )


def exclusion_reason(
    *,
    protection: ProtectionManifest,
    record_id: str,
    url: str = "",
    text_sha256: str = "",
) -> str | None:
    rid_h = _sha256_text(record_id.strip()) if record_id else ""
    if rid_h and rid_h in protection.excluded_record_id_sha256:
        return "excluded_record_id"
    if url:
        url_h = _sha256_text(normalize_url(url))
        if url_h in protection.excluded_url_sha256:
            return "excluded_url"
    if text_sha256 and text_sha256 in protection.excluded_text_sha256:
        return "excluded_text_hash"
    return None


def assert_not_excluded(**kwargs: Any) -> None:
    protection: ProtectionManifest = kwargs["protection"]
    reason = exclusion_reason(
        protection=protection,
        record_id=str(kwargs.get("record_id", "")),
        url=str(kwargs.get("url", "")),
        text_sha256=str(kwargs.get("text_sha256", "")),
    )
    if reason:
        raise BenchmarkProtectionError(f"Documento protegido ({reason})")