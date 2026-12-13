"""B58-READY: importação pertinência e manifesto 14 fontes."""

from __future__ import annotations

import json
from pathlib import Path

import yaml

from modules.datasets.benchmark_human_stage import (
    build_per_source_development_selection,
    import_pertinence_review_responses,
    validate_pertinence_fillable_instrument,
)
from modules.scrapers import PROJECT_ROOT


def test_pertinence_import_synthetic_fixture(tmp_path: Path) -> None:
    instrument = tmp_path / "instrument.jsonl"
    rows = [
        {
            "review_item_id": "PERT-0001",
            "document_id": "doc_a",
            "frozen_review_text": "Título A\n\nCorpo A",
            "human_review_required": True,
        },
        {
            "review_item_id": "PERT-0002",
            "document_id": "doc_b",
            "frozen_review_text": "Título B\n\nCorpo B",
            "human_review_required": True,
        },
    ]
    instrument.write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8"
    )
    validation = validate_pertinence_fillable_instrument(
        instrument_jsonl=instrument, split_path=None, expected_count=2
    )
    assert validation["ok"] is True

    good = import_pertinence_review_responses(
        [
            {
                "document_id": "doc_a",
                "review_decision": "eligible",
                "protocol": "pertinence_human_review_instrument_v1",
            },
            {"document_id": "doc_b", "abstention": True},
        ],
        instrument_jsonl=instrument,
    )
    assert good["ok"] is True
    assert good["n_validated"] == 2

    bad = import_pertinence_review_responses(
        [{"document_id": "doc_missing", "review_decision": "eligible"}],
        instrument_jsonl=instrument,
    )
    assert bad["ok"] is False
    assert bad["n_errors"] >= 1


def test_acceptance_manifest_lists_fourteen_development_sources() -> None:
    manifest_path = (
        PROJECT_ROOT
        / "configs/campaigns/sabesp_expansao_2026/benchmark/acceptance_manifest.yaml"
    )
    manifest = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
    dev = manifest.get("development_sets") or {}
    scope = (manifest.get("global_approval_scope") or {}).get("sources") or []
    assert len(scope) == 14
    for key in scope:
        assert key in dev, f"development_sets ausente: {key}"
    inv_ref = manifest.get("inventory_individual", "")
    assert "benchmark_inventory_individual_b58_20261213_030404" in inv_ref


def test_post_2026_runbook_generate_command_has_no_since_flag() -> None:
    path = (
        PROJECT_ROOT
        / "docs/research_trail/post_2026_resume_runbook_b58_20261213_030404.json"
    )
    runbook = json.loads(path.read_text(encoding="utf-8"))
    cmds = [c.get("command", "") for c in runbook.get("cli_commands") or []]
    generate_cmds = [c for c in cmds if "historical_collection_backlog generate" in c]
    assert generate_cmds
    assert all("--since" not in c for c in generate_cmds)


def test_development_selection_reproducible() -> None:
    inv_path = (
        PROJECT_ROOT
        / "docs/research_trail/benchmark_inventory_individual_b58_20261213_030404.json"
    )
    if not inv_path.is_file():
        return
    inv = json.loads(inv_path.read_text(encoding="utf-8"))
    a = build_per_source_development_selection(inv, stamp="20261213_030404")
    b = build_per_source_development_selection(inv, stamp="20261213_030404")
    assert a["sources"] == b["sources"]
    assert a["mandatory_source_count"] == 14