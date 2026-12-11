"""Carrega evidências verificáveis do repositório para matriz exec.md (B.47+)."""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from modules.scrapers import PROJECT_ROOT

_B43_STAMP = "20261210_090650"
_B39_INV_STAMP = "20261210_001333"
_B46_STAMP = "20261210_153000"
_TRAIL = PROJECT_ROOT / "docs/research_trail"


def resolve_trail_relpath(relpath: str) -> Path:
    """Aceita nome sob research_trail ou caminho já prefixado com docs/research_trail/."""
    text = relpath.replace("\\", "/").lstrip("/")
    prefix = "docs/research_trail/"
    if text.startswith(prefix):
        text = text[len(prefix) :]
    return _TRAIL / text


def _load_json(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _git_head() -> str | None:
    try:
        out = subprocess.check_output(
            ["git", "rev-parse", "HEAD"],
            cwd=PROJECT_ROOT,
            stderr=subprocess.DEVNULL,
            text=True,
        )
        return out.strip()
    except (subprocess.CalledProcessError, FileNotFoundError):
        return None


@dataclass
class ExecPlanEvidence:
    l2_head: str | None
    b46_acceptance: dict[str, Any] | None
    b46_freeze_readiness: dict[str, Any] | None
    consolidation_input: dict[str, Any] | None
    full_recollection_summary: dict[str, Any] | None
    coverage_matrix: dict[str, Any] | None
    source_registry: dict[str, Any] | None
    campaign_id: str
    scrapers_expansion: dict[str, Any] | None
    acceptance_manifest: dict[str, Any] | None
    benchmark_inventory: dict[str, Any] | None
    collection_protocol_exists: bool
    decision_register_exists: bool
    corpus_datasheet_exists: bool
    ledger_path: Path | None
    ledger_row_count: int | None
    coverage_state_counts: dict[str, int] = field(default_factory=dict)
    sources_verified_count: int = 0

    @property
    def candidate_count(self) -> int | None:
        if self.consolidation_input:
            return self.consolidation_input.get("candidate_distinct_ids")
        if self.full_recollection_summary:
            uni = (self.full_recollection_summary.get("global_universes_candidate") or {})
            return uni.get("distinct_record_ids")
        return None


def load_exec_plan_evidence(
    *,
    b46_stamp: str = _B46_STAMP,
    b39_inv_stamp: str = _B39_INV_STAMP,
    b43_stamp: str = _B43_STAMP,
    benchmark_inventory_relpath: str | None = None,
    coverage_matrix_relpath: str | None = None,
) -> ExecPlanEvidence:
    registry_path = PROJECT_ROOT / "configs/campaigns/sabesp_expansao_2026/source_registry.yaml"
    registry = yaml.safe_load(registry_path.read_text(encoding="utf-8")) if registry_path.is_file() else None

    scrapers_path = PROJECT_ROOT / "configs/scrapers_expansion.yaml"
    scrapers = yaml.safe_load(scrapers_path.read_text(encoding="utf-8")) if scrapers_path.is_file() else None

    manifest_path = (
        PROJECT_ROOT / "configs/campaigns/sabesp_expansao_2026/benchmark/acceptance_manifest.yaml"
    )
    acc_manifest = yaml.safe_load(manifest_path.read_text(encoding="utf-8")) if manifest_path.is_file() else None

    inv_path = resolve_trail_relpath(
        benchmark_inventory_relpath or "benchmark_inventory_individual_20261210.json"
    )
    inv_individual = _load_json(inv_path)

    cov = _load_json(
        resolve_trail_relpath(
            coverage_matrix_relpath or f"global_coverage_matrix_b39_recoleta_{b39_inv_stamp}.json"
        )
    )
    state_counts: dict[str, int] = {}
    if cov:
        for cell in cov.get("cells") or []:
            st = str(cell.get("consolidated_state") or "unknown")
            state_counts[st] = state_counts.get(st, 0) + 1

    ledger_path = _TRAIL / f"scientific_candidate_ledger_b43_{b43_stamp}.jsonl"
    ledger_rows: int | None = None
    if ledger_path.is_file():
        ledger_rows = sum(1 for line in ledger_path.read_text(encoding="utf-8").splitlines() if line.strip())

    site_keys = set((scrapers or {}).get("sites") or {})
    verified = 0
    for row in (registry or {}).get("sources") or []:
        key = row.get("scrapers_key") or row.get("source_id")
        if key in site_keys and row.get("adapter"):
            verified += 1

    return ExecPlanEvidence(
        l2_head=_git_head(),
        b46_acceptance=_load_json(_TRAIL / f"b46_acceptance_results_{b46_stamp}.json"),
        b46_freeze_readiness=_load_json(_TRAIL / f"candidate_freeze_readiness_b46_{b46_stamp}.json"),
        consolidation_input=_load_json(
            _TRAIL / f"scientific_consolidation_input_manifest_b43_{b43_stamp}.json"
        ),
        full_recollection_summary=_load_json(
            _TRAIL / f"full_recollection_inventory_summary_b39_{b39_inv_stamp}.json"
        ),
        coverage_matrix=cov,
        source_registry=registry,
        campaign_id="sabesp_expansao_2026",
        scrapers_expansion=scrapers,
        acceptance_manifest=acc_manifest,
        benchmark_inventory=inv_individual,
        collection_protocol_exists=(
            PROJECT_ROOT / "docs/documentation/collection_protocol_sabesp_expansion.md"
        ).is_file(),
        decision_register_exists=(PROJECT_ROOT / "docs/research_trail/decision-register.md").is_file(),
        corpus_datasheet_exists=(PROJECT_ROOT / "docs/documentation/corpus_datasheet.md").is_file(),
        ledger_path=ledger_path if ledger_path.is_file() else None,
        ledger_row_count=ledger_rows,
        coverage_state_counts=state_counts,
        sources_verified_count=verified,
    )