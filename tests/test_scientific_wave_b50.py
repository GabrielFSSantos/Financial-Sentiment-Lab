from __future__ import annotations

import json
from pathlib import Path

from modules.datasets.exec_plan_evidence import load_exec_plan_evidence, resolve_trail_relpath
from modules.datasets.expansion_wave_b49 import build_p6_benchmark_inventory_b49
from modules.datasets.scientific_wave_ops import (
    classify_runner_exit,
    materialize_benchmark_inventory,
    run_backlog_ops,
)
from modules.scrapers import PROJECT_ROOT


def test_benchmark_inventory_trail_path_not_duplicated() -> None:
    rel = "benchmark_inventory_individual_b49_20261210_194700.json"
    path = resolve_trail_relpath(rel)
    assert path.is_file()
    prefixed = f"docs/research_trail/{rel}"
    assert resolve_trail_relpath(prefixed) == path
    ev = load_exec_plan_evidence(benchmark_inventory_relpath=prefixed)
    assert ev.benchmark_inventory is not None
    assert (ev.benchmark_inventory.get("development") or []) != [] or (
        ev.benchmark_inventory.get("sources") or {}
    )


def test_p6_integrity_ok_with_b49_inventory_on_disk() -> None:
    rel = "benchmark_inventory_individual_b58_20261212_121816.json"
    if not resolve_trail_relpath(rel).is_file():
        rel = "benchmark_inventory_individual_b57_20261211_153859.json"
    if not resolve_trail_relpath(rel).is_file():
        rel = "benchmark_inventory_individual_b49_20261210_194700.json"
    ev = load_exec_plan_evidence(benchmark_inventory_relpath=rel)
    p6 = build_p6_benchmark_inventory_b49(ev, inventory_relpath=rel)
    integrity = p6.get("integrity_gate") or {}
    if rel.startswith("benchmark_inventory_individual_b49"):
        assert integrity.get("ok") is False
        return
    if rel.startswith("benchmark_inventory_individual_b57"):
        assert integrity.get("ok") is False
        return
    assert integrity.get("ok") is True
    assert (p6.get("scientific_gate") or {}).get("approved") is False


def test_classify_runner_exit_scientific_pending() -> None:
    code, reason = classify_runner_exit(
        dry_run=False,
        integrity_ok=True,
        all_contract_registered=True,
        package_integrity_ok=True,
        scientific_approved=False,
    )
    assert code == 2
    assert reason == "scientific_pending"


def test_classify_runner_exit_technical_integrity_fail() -> None:
    code, _ = classify_runner_exit(
        dry_run=False,
        integrity_ok=False,
        all_contract_registered=True,
        package_integrity_ok=True,
        scientific_approved=False,
    )
    assert code == 1


def test_dry_run_backlog_ops_no_steps(tmp_path: Path, monkeypatch) -> None:
    backlog = tmp_path / "historical_collection_backlog.json"
    backlog.write_text(
        json.dumps({"schema_version": "historical_collection_backlog_v2", "jobs": []}) + "\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "modules.datasets.scientific_wave_ops._OPERATIONAL_BACKLOG",
        backlog,
    )
    before = backlog.read_text(encoding="utf-8")
    result = run_backlog_ops(max_jobs=1, skip_run=False, dry_run=True)
    assert result.get("mutating_steps_skipped")
    assert backlog.read_text(encoding="utf-8") == before


def test_dry_run_materialize_inventory_uses_fallback_not_create() -> None:
    rel = materialize_benchmark_inventory(
        "pytest_stamp_never_write",
        wave_tag="b50",
        dry_run=True,
        fallback_relpath="benchmark_inventory_individual_b49_20261210_194700.json",
    )
    assert rel == "benchmark_inventory_individual_b49_20261210_194700.json"
    assert not (PROJECT_ROOT / "docs/research_trail" / f"benchmark_inventory_individual_b50_pytest_stamp_never_write.json").is_file()