"""Carregamento fail-closed do manifesto de proteção para desenvolvimento."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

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


def _default_formation_root() -> Path:
    env = os.environ.get("FSL_FORMATION_ROOT", "").strip()
    if env:
        return Path(env)
    meta = Path.home() / "GitHub/Workspaces/projects/financial-sentiment-lab/harness/stages/formation"
    if meta.is_dir():
        return meta
    return Path()


def default_freshness_sources() -> ProtectionFreshnessSources | None:
    formation = _default_formation_root()
    if not formation.is_dir():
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
    if sources is None:
        if attestation_path and attestation_path.is_file():
            return prot
        if os.environ.get("FSL_PROTECTION_FRESHNESS_ATTESTED", "").strip() == "1":
            return prot
        raise BenchmarkProtectionError(
            "fontes privadas indisponíveis para freshness; defina FSL_FORMATION_ROOT, "
            "FSL_PROTECTION_FRESHNESS_ATTESTED=1 com atestação documentada, ou require_freshness=False"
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