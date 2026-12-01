"""Apontador único do corpus oficial congelado (DR-037)."""

from __future__ import annotations

import json
import os
from pathlib import Path

from modules.common.paths import CONFIGS_DIR, PROJECT_ROOT


class OfficialCorpusError(RuntimeError):
    pass


def default_release_dir() -> Path:
    return PROJECT_ROOT / "data/campaigns/sabesp_mestrado/datasets/releases"


def resolve_official_corpus_csv(*, required: bool = True) -> Path:
    env = os.environ.get("FSL_OFFICIAL_CORPUS")
    if env:
        path = Path(env)
        if not path.is_absolute():
            path = PROJECT_ROOT / path
        if path.is_file():
            return path
        if required:
            raise OfficialCorpusError(f"FSL_OFFICIAL_CORPUS ausente ou inválido: {env}")
        return path

    campaign_yaml = CONFIGS_DIR / "campaigns" / "sabesp_mestrado" / "campaign.yaml"
    if campaign_yaml.is_file():
        import yaml

        meta = yaml.safe_load(campaign_yaml.read_text(encoding="utf-8")) or {}
        rel = (meta.get("corpus") or {}).get("csv")
        if rel:
            path = PROJECT_ROOT / rel
            if path.is_file():
                return path

    release = default_release_dir() / "corpus_official_v1.csv"
    if release.is_file():
        return release
    if required:
        raise OfficialCorpusError(
            "corpus oficial não encontrado — execute freeze-corpus ou defina FSL_OFFICIAL_CORPUS"
        )
    return release


def load_official_manifest() -> dict:
    manifest = default_release_dir() / "corpus_official_manifest.json"
    if not manifest.is_file():
        raise OfficialCorpusError(f"manifesto oficial ausente: {manifest}")
    return json.loads(manifest.read_text(encoding="utf-8"))