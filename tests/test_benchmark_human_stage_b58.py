"""B58-EXECUTION-READY: instrumentos humanos, importação e métricas."""

from __future__ import annotations

import json
from pathlib import Path

import yaml

from modules.datasets.annotation_eligibility import frozen_text_sha256
from modules.datasets.benchmark_human_stage import (
    _document_title_and_body,
    _materialize_source_instrument,
    _parse_abstention_flag,
    _sha_ids,
    build_per_source_development_selection,
    compute_benchmark_human_metrics,
    import_benchmark_human_responses,
    import_pertinence_review_responses,
    materialize_benchmark_dev_instruments,
    validate_pertinence_fillable_instrument,
)
from modules.scrapers import PROJECT_ROOT
from modules.scrapers.benchmark.manifest_gates import run_scientific_gate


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
    split_path = tmp_path / "split.json"
    split_path.write_text(
        json.dumps({"private_id_set_sha256": _sha_ids(["doc_a", "doc_b"])}),
        encoding="utf-8",
    )
    validation = validate_pertinence_fillable_instrument(
        instrument_jsonl=instrument, split_path=split_path, expected_count=2
    )
    assert validation["ok"] is True

    good = import_pertinence_review_responses(
        [
            {
                "document_id": "doc_a",
                "review_decision": "eligible",
                "protocol": "pertinence_human_review_instrument_v1",
            },
            {
                "document_id": "doc_b",
                "review_decision": "eligible",
                "abstention": "false",
            },
        ],
        instrument_jsonl=instrument,
        expected_documents=2,
    )
    assert good["import_integrity_ok"] is True
    assert good["n_validated"] == 2
    assert good["human_review_complete"] is True

    partial = import_pertinence_review_responses(
        [{"document_id": "doc_a", "review_decision": "eligible"}],
        instrument_jsonl=instrument,
    )
    assert partial["import_integrity_ok"] is True
    assert partial["human_review_complete"] is False
    assert "doc_b" in partial["missing_documents"]

    bad = import_pertinence_review_responses(
        [{"document_id": "doc_missing", "review_decision": "eligible"}],
        instrument_jsonl=instrument,
    )
    assert bad["import_integrity_ok"] is False


def test_abstention_parsing() -> None:
    assert _parse_abstention_flag("false") is False
    assert _parse_abstention_flag("true") is True
    assert _parse_abstention_flag(False) is False


def test_title_and_hash_multiparagraph_body() -> None:
    row = {
        "id": "g1_x",
        "source": "g1_economia",
        "titulo": "Título único",
        "noticia": "Parágrafo um.\n\nParágrafo dois.",
        "run_id": "nonexistent_run",
    }
    titulo, body = _document_title_and_body(row)
    assert titulo == "Título único"
    assert "Parágrafo dois" in body
    h = frozen_text_sha256(titulo, body)
    assert h == frozen_text_sha256("Título único", body)


def test_materialize_preserves_embedded_responses(tmp_path: Path) -> None:
    inv_row = {
        "id": "src_doc1",
        "source": "arsesp",
        "titulo": "T",
        "noticia": "Corpo",
        "url": "https://example.com/a",
    }
    path = tmp_path / "benchmark_dev_instrument_arsesp_b58ready.jsonl"
    path.write_text(
        json.dumps(
            {
                "document_id": "src_doc1",
                "source": "arsesp",
                "pertinence": "substantiva",
                "frozen_review_text_sha256": frozen_text_sha256("T", "Corpo"),
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    out = _materialize_source_instrument(
        path=path,
        ids=["src_doc1"],
        index_by_id={"src_doc1": inv_row},
        source="arsesp",
        benchmark_set="development",
        task_prefix="DEV",
    )
    assert out["action"] == "preserved_responses"
    assert "substantiva" in path.read_text(encoding="utf-8")


def test_p6_import_and_metrics_e2e(tmp_path: Path) -> None:
    instrument = tmp_path / "p6.jsonl"
    item = {
        "task_id": "DEV-arsesp-0001",
        "document_id": "doc1",
        "source": "arsesp",
        "benchmark_set": "development",
        "frozen_review_text_sha256": frozen_text_sha256("T", "B"),
        "title": "T",
        "extracted_title": "T",
        "extracted_body": "B",
    }
    instrument.write_text(json.dumps(item, ensure_ascii=False) + "\n", encoding="utf-8")
    imp = import_benchmark_human_responses(
        [
            {
                "document_id": "doc1",
                "identity_confirmed": "sim",
                "editorial_complete": "completo",
                "pertinence": "substantiva",
            }
        ],
        instrument_jsonl=instrument,
        expected_documents=1,
    )
    assert imp["human_review_complete"] is True
    metrics = compute_benchmark_human_metrics(
        imp["records"],
        automated_labels={"doc1": True},
    )
    assert metrics["pertinence_precision"] == 1.0
    assert metrics["pertinence_recall"] == 1.0


def test_scientific_gate_fixture_not_approved_without_metrics() -> None:
    manifest = {
        "acceptance_sets": {
            "cvm_ipe": {
                "frozen": True,
                "reference_artifact": "docs/research_trail/benchmark_independent_freeze_cvm_20261210.json",
                "independence_proven": False,
            }
        },
        "metrics": {
            "extraction": {"precision_min": 0.95, "recall_min": 0.95, "f1_min": 0.95},
            "pertinence": {"precision_min": 0.90, "recall_min": 0.90, "f1_min": 0.90},
        },
        "computed_acceptance_metrics": {},
    }
    out = run_scientific_gate(
        manifest=manifest,
        inventory={"development": [], "acceptance_candidates": []},
        integrity_ok=True,
    )
    assert out["approved"] is False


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


def test_dev_materialize_308_when_inventory_present(tmp_path: Path) -> None:
    inv_path = (
        PROJECT_ROOT
        / "docs/research_trail/benchmark_inventory_individual_b58_20261213_030404.json"
    )
    if not inv_path.is_file():
        return
    inv = json.loads(inv_path.read_text(encoding="utf-8"))
    selection = build_per_source_development_selection(inv, stamp="20261213_030404")
    total = sum(len(s.get("selected_document_ids") or []) for s in selection["sources"])
    assert total == 308
    manifest = materialize_benchmark_dev_instruments(inv, selection, state_root=tmp_path)
    assert manifest["selected_total"] == 308
    assert manifest["materialized_total"] == 308