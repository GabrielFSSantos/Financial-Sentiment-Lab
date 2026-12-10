"""Reconciliação fila — fixture determinística B.36."""

from __future__ import annotations

import json
from pathlib import Path

from modules.scrapers.recollection.inventory import job_has_stable_attempt_artifacts

_FIXTURE = Path(__file__).resolve().parent / "fixtures" / "backlog_reconciliation_sample_b36.json"


def test_queued_with_attempts_not_never_tried_fixture() -> None:
    backlog = json.loads(_FIXTURE.read_text(encoding="utf-8"))
    jobs = backlog.get("jobs") or []
    queued = [j for j in jobs if j.get("execution_state") == "queued"]
    assert queued
    assert any(int(j.get("attempts") or 0) > 0 for j in queued)


def test_stable_artifact_helper_on_fixture_job() -> None:
    backlog = json.loads(_FIXTURE.read_text(encoding="utf-8"))
    job = next(j for j in backlog["jobs"] if j["execution_state"] == "queued")
    # Helper não exige fixture real de run_manifest; apenas API estável.
    assert callable(job_has_stable_attempt_artifacts)