from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

import pytest

from modules.datasets.expansion_wave_b51 import (
    build_candidate_delivery_package_b51,
    build_p6_benchmark_inventory_b51,
    build_p7_coverage_reconciliation_b51,
)
from modules.datasets.exec_plan_compliance import build_exec_plan_compliance_matrix
from modules.datasets.exec_plan_evidence import load_exec_plan_evidence, resolve_trail_relpath
from modules.datasets.scientific_wave_ops import (
    parse_backlog_run_stdout,
    _run_backlog_subprocess,
    classify_runner_exit,
    materialize_coverage_matrix_successor,
    run_backlog_ops,
    summarize_matrix_diff,
)
from modules.scrapers.campaign.collection_execution_manifest import (
    campaign_effective_until,
    manifest_temporal_summary,
)
from modules.scrapers import PROJECT_ROOT


def test_campaign_effective_until_blocks_future_beyond_today() -> None:
    today = date(2026, 12, 10)
    eff = campaign_effective_until(today=today)
    assert eff <= today
    summary = manifest_temporal_summary()
    assert summary["observed_until"] <= summary["planned_end"]


def test_materialize_coverage_matrix_includes_collection_round(monkeypatch) -> None:
    seen: dict[str, str | None] = {}

    def fake_build_matrix(*, collection_round: str | None = None):
        seen["collection_round"] = collection_round
        return {
            "cells": [
                {
                    "source": "g1_economia",
                    "year": 2024,
                    "month": 1,
                    "consolidated_state": "not_executed",
                }
            ],
            "matrix_cells_content_sha256": "abc",
        }

    monkeypatch.setattr("modules.datasets.scientific_wave_ops.build_matrix", fake_build_matrix)
    stamp = "pytest_b51_matrix_round"
    out = resolve_trail_relpath(f"global_coverage_matrix_b51_recoleta_{stamp}.json")
    out.unlink(missing_ok=True)
    try:
        rel = materialize_coverage_matrix_successor(stamp, wave_tag="b51")
        written = json.loads(resolve_trail_relpath(rel).read_text(encoding="utf-8"))
        assert seen.get("collection_round") == "full_recollection_b11"
        assert written.get("collection_round") == "full_recollection_b11"
    finally:
        out.unlink(missing_ok=True)


def test_summarize_matrix_diff_detects_state_change() -> None:
    predecessor = {
        "cells": [
            {"source": "valor", "year": 2023, "month": 1, "consolidated_state": "not_executed"},
        ]
    }
    successor = {
        "cells": [
            {"source": "valor", "year": 2023, "month": 1, "consolidated_state": "complete_for_defined_routes"},
        ]
    }
    diff = summarize_matrix_diff(predecessor, successor)
    assert diff["changed_cells"] == 1


def test_p6_exame_acceptance_from_recounted() -> None:
    rel = "benchmark_inventory_individual_b50_20261210_210500.json"
    if not resolve_trail_relpath(rel).is_file():
        pytest.skip("inventário B50 ausente")
    ev = load_exec_plan_evidence(benchmark_inventory_relpath=rel)
    p6 = build_p6_benchmark_inventory_b51(ev, inventory_relpath=rel)
    br = p6.get("benchmark_reconciliation") or {}
    assert int(br.get("exame_inventory_acceptance_count") or 0) == int(
        br.get("exame_manifest_acceptance") or 0
    )


def test_p7_matrix_path_matches_successor() -> None:
    cov_rel = "global_coverage_matrix_b50_recoleta_20261210_210500.json"
    if not resolve_trail_relpath(cov_rel).is_file():
        pytest.skip("matriz B50 ausente")
    ev = load_exec_plan_evidence(coverage_matrix_relpath=cov_rel)
    p7 = build_p7_coverage_reconciliation_b51(ev, coverage_matrix_relpath=cov_rel)
    assert p7.get("coverage_matrix_path") == f"docs/research_trail/{cov_rel}"
    assert p7.get("temporal_cut") == manifest_temporal_summary()["observed_until"]


def test_run_backlog_ops_missing_backlog_is_error(tmp_path: Path, monkeypatch) -> None:
    missing = tmp_path / "missing_backlog.json"
    monkeypatch.setattr(
        "modules.datasets.scientific_wave_ops._OPERATIONAL_BACKLOG",
        missing,
    )
    result = run_backlog_ops(max_jobs=1, skip_run=True, dry_run=False)
    assert result.get("ok") is False
    assert result.get("error") == "operational_backlog_missing"


def test_classify_runner_exit_backlog_technical_not_scientific_2() -> None:
    code, reason = classify_runner_exit(
        dry_run=False,
        integrity_ok=True,
        all_contract_registered=True,
        package_integrity_ok=True,
        scientific_approved=False,
        backlog_ok=False,
    )
    assert code == 1
    assert reason == "backlog_technical_failure"


def test_classify_runner_exit_partial_work_not_exit_2() -> None:
    code, reason = classify_runner_exit(
        dry_run=False,
        integrity_ok=True,
        all_contract_registered=True,
        package_integrity_ok=True,
        scientific_approved=False,
        backlog_ok=True,
        backlog_partial=True,
    )
    assert code == 0
    assert reason == "operational_partial_work_remaining"


def test_run_backlog_subprocess_emits_start_before_completion(tmp_path: Path) -> None:
    import io
    from contextlib import redirect_stderr

    script = tmp_path / "slow_stderr.py"
    script.write_text(
        "import sys, time\nprint('OUT')\nsys.stderr.write('MID\\n'); sys.stderr.flush()\n"
        "time.sleep(0.05)\n",
        encoding="utf-8",
    )
    log_path = tmp_path / "progress.log"
    err_lines: list[str] = []

    class _Sink:
        def write(self, data: str) -> int:
            err_lines.append(data)
            return len(data)

        def flush(self) -> None:
            pass

    progress_buf = io.StringIO()
    with redirect_stderr(progress_buf):
        proc = _run_backlog_subprocess(
            [sys.executable, str(script)],
            env={**__import__("os").environ},
            stderr_sink=_Sink(),  # type: ignore[arg-type]
            progress_log=log_path,
            progress_label="slow",
        )
    assert proc.stdout == "OUT\n"
    progress_text = progress_buf.getvalue()
    assert "subprocess:start slow" in progress_text
    assert "subprocess:done slow" in progress_text
    assert any("MID" in chunk for chunk in err_lines)
    log_text = log_path.read_text(encoding="utf-8")
    assert log_text.index("subprocess:start") < log_text.index("subprocess:done")


def test_run_backlog_subprocess_streams_stderr_to_sink(tmp_path: Path) -> None:
    script = tmp_path / "echo_stderr.py"
    script.write_text(
        "import sys\nprint('OUT')\nprint('ERR', file=sys.stderr)\n",
        encoding="utf-8",
    )
    err_lines: list[str] = []

    class _Sink:
        def write(self, data: str) -> int:
            err_lines.append(data)
            return len(data)

        def flush(self) -> None:
            pass

    proc = _run_backlog_subprocess(
        [sys.executable, str(script)],
        env={**__import__("os").environ},
        stderr_sink=_Sink(),  # type: ignore[arg-type]
    )
    assert proc.stdout == "OUT\n"
    assert any("ERR" in chunk for chunk in err_lines)


def test_run_backlog_ops_invalid_manifest_is_error(monkeypatch, tmp_path: Path) -> None:
    backlog = tmp_path / "historical_collection_backlog.json"
    backlog.write_text(
        json.dumps({"schema_version": "historical_collection_backlog_v2", "jobs": []}) + "\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "modules.datasets.scientific_wave_ops._OPERATIONAL_BACKLOG",
        backlog,
    )
    missing_manifest = tmp_path / "nope.json"
    result = run_backlog_ops(
        max_jobs=1,
        skip_run=True,
        dry_run=False,
        manifest_path=str(missing_manifest),
        require_manifest=True,
    )
    assert result.get("ok") is False
    assert "execution_manifest_missing" in str(result.get("error"))


def test_parse_backlog_run_stdout_stop_prefix_then_payload() -> None:
    stdout = (
        '{"honored": "stop_after_batch", "path": "/tmp/stop", "skipped_remaining": 4}\n'
        '{"started": 2, "states": {"execution": {"exited": 1}}}\n'
    )
    payload = parse_backlog_run_stdout(stdout)
    assert payload.get("started") == 2


def test_run_backlog_ops_invalid_json_stdout_fails(monkeypatch, tmp_path: Path) -> None:
    backlog = tmp_path / "historical_collection_backlog.json"
    backlog.write_text(
        json.dumps({"schema_version": "historical_collection_backlog_v2", "jobs": []}) + "\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "modules.datasets.scientific_wave_ops._OPERATIONAL_BACKLOG",
        backlog,
    )

    def _bad_run(*args, **kwargs):
        return __import__("subprocess").CompletedProcess(args[0], 0, "not-json", "")

    monkeypatch.setattr(
        "modules.datasets.scientific_wave_ops._run_backlog_subprocess",
        _bad_run,
    )
    manifest = PROJECT_ROOT / "docs/research_trail/_pytest_manifest_b53_tmp.json"
    manifest.write_text(
        json.dumps({"collection_round": "full_recollection_b11"}) + "\n",
        encoding="utf-8",
    )
    try:
        result = run_backlog_ops(
            max_jobs=1,
            skip_run=False,
            dry_run=False,
            skip_reconcile=True,
            skip_generate=True,
            manifest_path=str(manifest.relative_to(PROJECT_ROOT)),
            max_batches=1,
            pass_modes=["not_executed"],
        )
    finally:
        manifest.unlink(missing_ok=True)
    assert result.get("ok") is False
    assert "backlog_run_invalid_json" in str(result.get("error"))


def test_resume_runbook_matches_artifact_index(monkeypatch) -> None:
    stamp = "pytest_runbook_alignment"
    paths = {
        "post_2026_resume_runbook": f"docs/research_trail/post_2026_resume_runbook_b56_{stamp}.json",
        "coverage_matrix": "docs/research_trail/global_coverage_matrix_b39_recoleta_20261210_001333.json",
        "p7_coverage_reconciliation": "docs/research_trail/p7_coverage_reconciliation_b56_{stamp}.json".format(
            stamp=stamp
        ),
    }
    cov = resolve_trail_relpath("global_coverage_matrix_b39_recoleta_20261210_001333.json")
    if not cov.is_file():
        pytest.skip("matriz B39 ausente")
    compliance = build_exec_plan_compliance_matrix(
        wave="B56",
        stamp=stamp,
        evidence=load_exec_plan_evidence(coverage_matrix_relpath=cov.relative_to(PROJECT_ROOT).as_posix().replace("docs/research_trail/", "")),
        exec_plan_sha256="0" * 64,
        sources_all_contract_pass=True,
        p6_integrity_ok=True,
    )
    p6 = {
        "schema_version": "p6_benchmark_inventory_v1",
        "wave": "B56",
        "integrity_gate": {"ok": True},
        "scientific_gate": {"approved": False},
    }
    pkg = build_candidate_delivery_package_b51(
        stamp=stamp,
        compliance=compliance,
        artifact_paths=paths,
        p6=p6,
        sources={"all_contract_registered": True},
        wave="B56",
        predecessor_stamp="20261211_031519",
        wave_local_keys=frozenset(paths.keys()),
    )
    assert pkg["resume_runbook"] == paths["post_2026_resume_runbook"]
    checks = {
        c["id"]: c
        for c in (pkg.get("package_semantic_validation") or {}).get("checks") or []
    }
    assert checks["resume_runbook_matches_artifact_index"]["ok"] is True


def test_dry_run_backlog_ops_ok(tmp_path: Path, monkeypatch) -> None:
    backlog = tmp_path / "historical_collection_backlog.json"
    backlog.write_text(
        json.dumps({"schema_version": "historical_collection_backlog_v2", "jobs": []}) + "\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "modules.datasets.scientific_wave_ops._OPERATIONAL_BACKLOG",
        backlog,
    )
    result = run_backlog_ops(max_jobs=1, skip_run=False, dry_run=True)
    assert result.get("ok") is True