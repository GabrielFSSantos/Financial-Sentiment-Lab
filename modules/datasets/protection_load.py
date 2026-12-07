"""Carregamento fail-closed do manifesto de proteção para desenvolvimento."""

from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from modules.datasets.benchmark_protection import (
    BenchmarkProtectionError,
    ProtectionManifest,
    load_protection_manifest,
    verify_protection_source_freshness,
)
from modules.scrapers import PROJECT_ROOT


@dataclass(frozen=True)
class ProtectionFreshnessSources:
    sampling_manifest: Path
    exposure_registry: Path
    holdout_news_ids_csv: Path
    strict_corpus_csv: Path


def _default_formation_root() -> Path | None:
    env = os.environ.get("FSL_FORMATION_ROOT", "").strip()
    if env:
        candidate = Path(env)
        return candidate if candidate.is_dir() else None
    meta = Path.home() / "GitHub/Workspaces/projects/financial-sentiment-lab/harness/stages/formation"
    return meta if meta.is_dir() else None


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def validate_protection_freshness_attestation(
    attestation_path: Path,
    *,
    manifest_path: Path,
    prot: ProtectionManifest,
) -> None:
    """Atestação vinculada ao manifesto de proteção — não aceita arquivo arbitrário."""
    if not attestation_path.is_file():
        raise BenchmarkProtectionError(f"atestação ausente: {attestation_path}")
    try:
        payload: dict[str, Any] = json.loads(attestation_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise BenchmarkProtectionError(f"atestação JSON inválida: {exc}") from exc
    if payload.get("schema_version") != "protection_freshness_attestation_v1":
        raise BenchmarkProtectionError("schema da atestação deve ser protection_freshness_attestation_v1")
    if payload.get("revoked"):
        raise BenchmarkProtectionError("atestação revogada")
    if payload.get("superseded_by"):
        raise BenchmarkProtectionError("atestação substituída por versão mais recente")
    for field in ("campaign_id", "scope", "purpose", "issuer", "issued_at"):
        if not str(payload.get(field) or "").strip():
            raise BenchmarkProtectionError(f"campo obrigatório ausente na atestação: {field}")
    expected_manifest = _sha256_file(manifest_path)
    declared_manifest = str(payload.get("protection_manifest_sha256") or "").strip().lower()
    if not declared_manifest or declared_manifest != expected_manifest:
        raise BenchmarkProtectionError("atestação não corresponde ao manifesto de proteção atual")
    if str(payload.get("campaign_id") or "").strip() != str(prot.raw.get("campaign_id") or "").strip():
        raise BenchmarkProtectionError("campaign_id da atestação diverge do manifesto")
    if str(payload.get("purpose") or "").strip() != str(prot.purpose or "").strip():
        raise BenchmarkProtectionError("purpose da atestação diverge do manifesto")
    result = str(payload.get("validation_result") or "").strip().lower()
    if result not in {"ok", "passed"}:
        raise BenchmarkProtectionError("validation_result da atestação deve ser ok ou passed")
    source_hashes = payload.get("source_hashes")
    if not isinstance(source_hashes, dict) or not source_hashes:
        raise BenchmarkProtectionError("source_hashes obrigatório na atestação")
    _validate_attestation_timestamps(payload)
    _validate_attestation_source_hashes(source_hashes, prot=prot)


def _validate_attestation_timestamps(payload: dict[str, Any]) -> None:
    issued_raw = str(payload.get("issued_at") or "").strip()
    try:
        issued = datetime.fromisoformat(issued_raw.replace("Z", "+00:00"))
    except ValueError as exc:
        raise BenchmarkProtectionError("issued_at inválido na atestação") from exc
    now = datetime.now(ZoneInfo("America/Sao_Paulo"))
    if issued.tzinfo is None:
        issued = issued.replace(tzinfo=ZoneInfo("America/Sao_Paulo"))
    if issued > now:
        raise BenchmarkProtectionError("issued_at no futuro")
    expires_raw = str(payload.get("expires_at") or "").strip()
    if expires_raw:
        try:
            expires = datetime.fromisoformat(expires_raw.replace("Z", "+00:00"))
        except ValueError as exc:
            raise BenchmarkProtectionError("expires_at inválido na atestação") from exc
        if expires.tzinfo is None:
            expires = expires.replace(tzinfo=ZoneInfo("America/Sao_Paulo"))
        if expires < now:
            raise BenchmarkProtectionError("atestação expirada")


def _validate_attestation_source_hashes(
    source_hashes: dict[str, Any],
    *,
    prot: ProtectionManifest,
) -> None:
    _hex64 = re.compile(r"^[a-f0-9]{64}$")
    field_map = {
        "official_sampling_manifest_sha256": None,
        "exposure_registry_sha256": None,
        "holdout_news_ids_sha256": None,
        "strict_corpus_sha256": None,
    }
    for key in field_map:
        declared = str(source_hashes.get(key) or prot.raw.get(key) or "").strip().lower()
        if not declared or not _hex64.match(declared):
            raise BenchmarkProtectionError(f"hash ausente ou inválido na atestação: {key}")
        manifest_declared = str(prot.raw.get(key) or "").strip().lower()
        if manifest_declared and declared != manifest_declared:
            raise BenchmarkProtectionError(f"hash diverge do manifesto de proteção: {key}")


def default_freshness_sources() -> ProtectionFreshnessSources | None:
    formation = _default_formation_root()
    if formation is None or not formation.is_dir():
        return None
    return ProtectionFreshnessSources(
        sampling_manifest=formation
        / "plans/mestrado_iti/sampling_manifest_OFFICIAL_20261202_DEFINITIVE.json",
        exposure_registry=formation / "plans/mestrado_iti/exposure_registry.json",
        holdout_news_ids_csv=PROJECT_ROOT / "outputs/corpus_inventory/iti_v2_p02/holdout_news_ids.csv",
        strict_corpus_csv=PROJECT_ROOT / "data/water_utilities_corpus/articles_strict_sabesp.csv",
    )


def load_protection_for_development(
    manifest_path: Path,
    *,
    require_freshness: bool = True,
    attestation_path: Path | None = None,
) -> ProtectionManifest:
    """Carrega proteção e valida freshness quando fontes privadas existem."""
    prot = load_protection_manifest(manifest_path, required=True)
    if not require_freshness:
        return prot
    sources = default_freshness_sources()
    attestation = attestation_path
    if attestation is None:
        default_att = (
            PROJECT_ROOT
            / "configs/campaigns/sabesp_expansao_2026/benchmark/protection_freshness_attestation.json"
        )
        if default_att.is_file():
            attestation = default_att
    if sources is None:
        if attestation:
            validate_protection_freshness_attestation(
                attestation, manifest_path=manifest_path, prot=prot
            )
            if os.environ.get("FSL_PROTECTION_FRESHNESS_ATTESTED", "").strip() != "1":
                raise BenchmarkProtectionError(
                    "atestação presente mas FSL_PROTECTION_FRESHNESS_ATTESTED=1 é obrigatório "
                    "quando fontes privadas não estão montadas"
                )
            return prot
        raise BenchmarkProtectionError(
            "fontes privadas indisponíveis para freshness; defina FSL_FORMATION_ROOT ou "
            "forneça atestação válida + FSL_PROTECTION_FRESHNESS_ATTESTED=1, ou require_freshness=False"
        )
    missing = [label for label, p in (
        ("sampling", sources.sampling_manifest),
        ("exposure", sources.exposure_registry),
        ("holdout", sources.holdout_news_ids_csv),
        ("strict", sources.strict_corpus_csv),
    ) if not p.is_file()]
    if missing:
        raise BenchmarkProtectionError(f"fontes freshness incompletas: {missing}")
    errs = verify_protection_source_freshness(
        prot,
        sampling_manifest=sources.sampling_manifest,
        exposure_registry=sources.exposure_registry,
        holdout_csv=sources.holdout_news_ids_csv,
        strict_corpus=sources.strict_corpus_csv,
    )
    if errs:
        raise BenchmarkProtectionError("; ".join(errs))
    return prot