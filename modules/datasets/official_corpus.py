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


def verify_official_release(release_dir: Path | None = None) -> dict:
    release_dir = release_dir or default_release_dir()
    manifest_path = release_dir / "corpus_official_manifest.json"
    if not manifest_path.is_file():
        return {"ok": False, "error": "manifest ausente", "release_dir": str(release_dir)}
    import hashlib

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    checks: list[str] = []
    for name, key in (
        ("corpus_official_v1.csv", "artifact_csv_sha256"),
        ("corpus_official_v1.jsonl", "artifact_jsonl_sha256"),
        ("corpus_official_inventory.jsonl", "artifact_inventory_sha256"),
    ):
        path = release_dir / name
        if not path.is_file():
            checks.append(f"ausente:{name}")
            continue
        sha = hashlib.sha256(path.read_bytes()).hexdigest()
        expected = manifest.get(key)
        if expected and sha != expected:
            checks.append(f"hash:{name}")
    ok = manifest.get("status") == "frozen" and not checks
    return {
        "ok": ok,
        "status": manifest.get("status"),
        "corpus_official_version": manifest.get("corpus_official_version"),
        "release_dir": str(release_dir),
        "checks_failed": checks,
        "manifest_sha256": hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
    }


def load_official_manifest() -> dict:
    manifest = default_release_dir() / "corpus_official_manifest.json"
    if not manifest.is_file():
        raise OfficialCorpusError(f"manifesto oficial ausente: {manifest}")
    return json.loads(manifest.read_text(encoding="utf-8"))