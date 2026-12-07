"""Gate de integridade P8 — casos negativos."""

import hashlib
import json
from pathlib import Path

import pytest

from modules.datasets.p8_integrity_gate import run_p8_integrity_gate


def _minimal_build(tmp_path: Path) -> tuple[Path, dict]:
    build = tmp_path / "build"
    build.mkdir()
    rec = {"id": "doc_a", "text_sha256": "a" * 64}
    (build / "inventory.jsonl").write_text(json.dumps(rec) + "\n", encoding="utf-8")
    (build / "dataset.jsonl").write_text(json.dumps({**rec, "body": "x"}) + "\n", encoding="utf-8")
    (build / "eligible_dataset.jsonl").write_text((build / "dataset.jsonl").read_text(), encoding="utf-8")
    for name in (
        "deduplicated_view.jsonl",
        "inclusion_ledger.jsonl",
        "quarantine.jsonl",
        "structural_review.jsonl",
        "input_runs_manifest.json",
        "quality_report.json",
        "comparison_official_v2.json",
    ):
        (build / name).write_text("{}\n" if name.endswith(".json") else "", encoding="utf-8")
    (build / "families.json").write_text('{"families": []}', encoding="utf-8")
    (build / "comparison_official_v2.json").write_text(
        json.dumps({"state": "performed"}), encoding="utf-8"
    )
    manifest = {
        "schema_version": "expansion_p8_v3",
        "promote_automatically": False,
        "p8_state": "dataset_materialized",
        "build_contract": {"require_official_v2_comparison": True},
        "comparison_official_v2": {"state": "performed"},
        "counts": {"inventory_physical_records": 1, "eligible_physical_records": 1},
        "artifact_sha256": {},
    }
    for rel in (
        "inventory.jsonl",
        "dataset.jsonl",
        "eligible_dataset.jsonl",
        "deduplicated_view.jsonl",
        "families.json",
        "inclusion_ledger.jsonl",
        "quarantine.jsonl",
        "structural_review.jsonl",
        "input_runs_manifest.json",
        "quality_report.json",
        "comparison_official_v2.json",
    ):
        manifest["artifact_sha256"][rel] = hashlib.sha256((build / rel).read_bytes()).hexdigest()
    (build / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return build, manifest


def test_quarantine_in_dataset_fails(tmp_path: Path) -> None:
    build, manifest = _minimal_build(tmp_path)
    q = {"id": "doc_a", "reason": "empty_body"}
    (build / "quarantine.jsonl").write_text(json.dumps(q) + "\n", encoding="utf-8")
    gate = run_p8_integrity_gate(build_dir=build, manifest=manifest)
    assert not gate["ok"]
    assert any("quarentena" in e for e in gate["errors"])


def test_comparison_required_not_performed(tmp_path: Path) -> None:
    build, manifest = _minimal_build(tmp_path)
    manifest["comparison_official_v2"] = {"state": "comparison_not_performed"}
    gate = run_p8_integrity_gate(build_dir=build, manifest=manifest)
    assert not gate["ok"]


def test_promote_automatically_fails(tmp_path: Path) -> None:
    build, manifest = _minimal_build(tmp_path)
    manifest["promote_automatically"] = True
    gate = run_p8_integrity_gate(build_dir=build, manifest=manifest)
    assert not gate["ok"]