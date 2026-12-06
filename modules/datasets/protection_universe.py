"""Construção do universo de exclusão para desenvolvimento (fontes autoritativas)."""

from __future__ import annotations

import csv
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from modules.datasets.exposure_policy import ExposurePolicyError, load_blocks_evaluation, load_registry

DEV_BLOCK_EXPOSURE_CLASSES = frozenset(
    {
        "holdout_temporal",
        "official_campaign_sample",
        "frozen_human_annotation",
    }
)


@dataclass(frozen=True)
class ProtectionUniverseSources:
    sampling_manifest: Path
    exposure_registry: Path
    holdout_news_ids_csv: Path
    strict_corpus_csv: Path
    benchmark_exposure_expansion: Path | None = None


def holdout_ids_from_csv(path: Path) -> set[str]:
    if not path.is_file():
        return set()
    ids: set[str] = set()
    with path.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            nid = (row.get("id") or row.get("news_id") or "").strip()
            if nid:
                ids.add(nid)
    return ids


def build_dev_exclusion_universe(
    sources: ProtectionUniverseSources,
    *,
    strict: bool = True,
) -> tuple[set[str], dict[str, list[str]], dict[str, Any]]:
    """IDs proibidos para seleção/desenvolvimento de benchmark jornalístico."""
    if strict:
        for label, path in (
            ("sampling_manifest", sources.sampling_manifest),
            ("exposure_registry", sources.exposure_registry),
            ("holdout_csv", sources.holdout_news_ids_csv),
            ("strict_corpus", sources.strict_corpus_csv),
        ):
            if not path.is_file():
                raise ExposurePolicyError(f"Fonte obrigatória ausente ({label}): {path}")

    official_ids: set[str] = set()
    if sources.sampling_manifest.is_file():
        official_ids = set(
            json.loads(sources.sampling_manifest.read_text(encoding="utf-8")).get("news_ids") or []
        )

    hold_csv = holdout_ids_from_csv(sources.holdout_news_ids_csv)
    registry = (
        load_registry(sources.exposure_registry, required=strict, strict=False)
        if sources.exposure_registry.is_file()
        else {}
    )
    by_id: dict[str, dict] = registry.get("by_id") or {}

    hold_reg = {nid for nid, meta in by_id.items() if meta.get("exposure_class") == "holdout_temporal"}
    class_dev = {
        nid
        for nid, meta in by_id.items()
        if str(meta.get("exposure_class") or "") in DEV_BLOCK_EXPOSURE_CLASSES
    }

    expansion_dev: set[str] = set()
    if sources.benchmark_exposure_expansion and sources.benchmark_exposure_expansion.is_file():
        data = json.loads(sources.benchmark_exposure_expansion.read_text(encoding="utf-8"))
        for block in data.get("development_blocked_ids") or []:
            if isinstance(block, str):
                expansion_dev.add(block)

    excluded: set[str] = set()
    reasons: dict[str, list[str]] = {}

    def tag(nid: str, cat: str) -> None:
        excluded.add(nid)
        reasons.setdefault(nid, [])
        if cat not in reasons[nid]:
            reasons[nid].append(cat)

    for nid in official_ids:
        tag(nid, "official_sample_120")
    for nid in hold_csv:
        tag(nid, "holdout_temporal_csv")
    for nid in hold_reg:
        tag(nid, "holdout_temporal_registry")
    for nid in class_dev:
        tag(nid, "exposure_class_blocks_development")
    for nid in expansion_dev:
        tag(nid, "expansion_dev_block_list")

    eval_only_blocks = (
        load_blocks_evaluation(sources.exposure_registry, required=strict)
        if sources.exposure_registry.is_file()
        else frozenset()
    )
    meta_counts = {
        "official_sample_120": len(official_ids),
        "holdout_temporal_csv": len(hold_csv),
        "holdout_temporal_registry": len(hold_reg),
        "exposure_class_blocks_development": len(class_dev),
        "expansion_dev_block_list": len(expansion_dev),
        "blocks_evaluation_registry_total": len(eval_only_blocks),
        "blocks_evaluation_not_in_dev_union": len(set(eval_only_blocks) - excluded),
        "universe_dev_excluded_distinct_ids": len(excluded),
    }
    return excluded, reasons, meta_counts


def load_strict_corpus_index(path: Path) -> dict[str, dict[str, str]]:
    if not path.is_file():
        return {}
    try:
        csv.field_size_limit(min(sys.maxsize, 10_000_000))
    except OverflowError:
        csv.field_size_limit(10_000_000)
    index: dict[str, dict[str, str]] = {}
    with path.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            rid = (row.get("id") or "").strip()
            if rid:
                index[rid] = row
    return index