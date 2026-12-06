"""Proteção científica para seleção e benchmark (fail-closed)."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from modules.scrapers.schema.csv import normalize_url

SUPPORTED_SCHEMA = frozenset({"scientific_protection_v1", "scientific_protection_v2"})
_HEX64 = re.compile(r"^[a-f0-9]{64}$")


class BenchmarkProtectionError(RuntimeError):
    pass


def _sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _validate_hash_list(values: Any, *, field: str) -> frozenset[str]:
    if values is None:
        return frozenset()
    if not isinstance(values, list):
        raise BenchmarkProtectionError(f"{field} deve ser lista")
    out: set[str] = set()
    for item in values:
        h = str(item).strip().lower()
        if not _HEX64.match(h):
            raise BenchmarkProtectionError(f"{field}: hash inválido")
        out.add(h)
    return frozenset(out)


@dataclass(frozen=True)
class ProtectionManifest:
    path: Path
    schema_version: str
    purpose: str
    excluded_record_id_sha256: frozenset[str]
    excluded_url_sha256: frozenset[str]
    excluded_text_sha256: frozenset[str]
    excluded_family_id_sha256: frozenset[str]
    counts_by_category: dict[str, int]
    raw: dict[str, Any]


def _dev_hash_sets(payload: dict[str, Any]) -> tuple[frozenset[str], frozenset[str], frozenset[str], frozenset[str]]:
    """Conjuntos para exclusão de desenvolvimento (v2 explícito; v1 legado)."""
    rid = _validate_hash_list(
        payload.get("excluded_for_development_record_id_sha256")
        or payload.get("excluded_record_id_sha256"),
        field="excluded_record_id_sha256",
    )
    url = _validate_hash_list(
        payload.get("excluded_for_development_url_sha256") or payload.get("excluded_url_sha256"),
        field="excluded_url_sha256",
    )
    text = _validate_hash_list(
        payload.get("excluded_for_development_text_sha256") or payload.get("excluded_text_sha256"),
        field="excluded_text_sha256",
    )
    fam = _validate_hash_list(
        payload.get("excluded_for_development_family_id_sha256") or [],
        field="excluded_family_id_sha256",
    )
    return rid, url, text, fam


def verify_protection_source_freshness(
    manifest: ProtectionManifest,
    *,
    sampling_manifest: Path | None = None,
    exposure_registry: Path | None = None,
    holdout_csv: Path | None = None,
    strict_corpus: Path | None = None,
) -> list[str]:
    """Retorna divergências entre hashes declarados e arquivos atuais (vazio = OK)."""
    raw = manifest.raw
    checks = [
        ("official_sampling_manifest_sha256", sampling_manifest),
        ("exposure_registry_sha256", exposure_registry),
        ("holdout_news_ids_sha256", holdout_csv),
        ("strict_corpus_sha256", strict_corpus),
    ]
    errors: list[str] = []
    for field, path in checks:
        expected = str(raw.get(field) or "").strip().lower()
        if not expected:
            continue
        if path is None or not path.is_file():
            errors.append(f"fonte ausente para verificação: {field}")
            continue
        actual = hashlib.sha256(path.read_bytes()).hexdigest()
        if actual != expected:
            errors.append(f"manifesto desatualizado: {field}")
    declared_universe = int(raw.get("universe_dev_excluded_distinct_ids") or 0)
    cat_universe = int((raw.get("counts_by_category") or {}).get("universe_dev_excluded_distinct_ids") or 0)
    if declared_universe and cat_universe and declared_universe != cat_universe:
        errors.append("inconsistência universe_dev_excluded_distinct_ids vs counts_by_category")
    rid, url, text, fam = _dev_hash_sets(raw)
    if not rid:
        errors.append("universo dev record_id vazio")
    return errors


def load_protection_manifest(path: Path, *, required: bool = True) -> ProtectionManifest:
    if not path.is_file():
        if required:
            raise BenchmarkProtectionError(
                f"Manifesto de proteção obrigatório ausente: {path}"
            )
        return ProtectionManifest(
            path=path,
            schema_version="",
            purpose="",
            excluded_record_id_sha256=frozenset(),
            excluded_url_sha256=frozenset(),
            excluded_text_sha256=frozenset(),
            excluded_family_id_sha256=frozenset(),
            counts_by_category={},
            raw={},
        )
    payload = json.loads(path.read_text(encoding="utf-8"))
    version = str(payload.get("schema_version", ""))
    if version not in SUPPORTED_SCHEMA:
        raise BenchmarkProtectionError(f"schema_version não suportado: {version}")

    copy = dict(payload)
    expected = str(copy.pop("content_sha256", "")).strip().lower()
    if not expected or not _HEX64.match(expected):
        raise BenchmarkProtectionError("content_sha256 obrigatório e inválido")
    digest = hashlib.sha256(
        json.dumps(copy, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()
    if digest != expected:
        raise BenchmarkProtectionError("content_sha256 do manifesto de proteção diverge")

    if version == "scientific_protection_v2":
        for field in ("campaign_id", "scope", "purpose"):
            if not str(payload.get(field) or "").strip():
                raise BenchmarkProtectionError(f"campo obrigatório ausente: {field}")

    counts = payload.get("counts_by_category")
    if not isinstance(counts, dict) or not counts:
        raise BenchmarkProtectionError("counts_by_category obrigatório (fail-closed)")

    rid, url, text, fam = _dev_hash_sets(payload)
    if required and not rid and not url and not text and not fam:
        raise BenchmarkProtectionError("manifesto sem exclusões de desenvolvimento (vazio indevido)")

    return ProtectionManifest(
        path=path,
        schema_version=version,
        purpose=str(payload.get("purpose", "")),
        excluded_record_id_sha256=rid,
        excluded_url_sha256=url,
        excluded_text_sha256=text,
        excluded_family_id_sha256=fam,
        counts_by_category={str(k): int(v) for k, v in counts.items()},
        raw=payload,
    )


def exclusion_reason(
    *,
    protection: ProtectionManifest,
    record_id: str,
    url: str = "",
    text_sha256: str = "",
    family_id: str = "",
) -> str | None:
    rid_h = _sha256_text(record_id.strip()) if record_id else ""
    if rid_h and rid_h in protection.excluded_record_id_sha256:
        return "excluded_record_id"
    if url:
        url_h = _sha256_text(normalize_url(url))
        if url_h in protection.excluded_url_sha256:
            return "excluded_url"
    tsha = text_sha256.strip().lower()
    if tsha and tsha in protection.excluded_text_sha256:
        return "excluded_text_hash"
    if family_id:
        fh = _sha256_text(family_id.strip())
        if fh in protection.excluded_family_id_sha256:
            return "excluded_family_id"
    return None


def assert_not_excluded(**kwargs: Any) -> None:
    protection: ProtectionManifest = kwargs["protection"]
    reason = exclusion_reason(
        protection=protection,
        record_id=str(kwargs.get("record_id", "")),
        url=str(kwargs.get("url", "")),
        text_sha256=str(kwargs.get("text_sha256", "")),
        family_id=str(kwargs.get("family_id", "")),
    )
    if reason:
        raise BenchmarkProtectionError(f"Documento protegido ({reason})")