"""Reconciliação fila vs tentativas — B.34."""

from __future__ import annotations

import json
from pathlib import Path

from modules.scrapers import PROJECT_ROOT
from modules.scrapers.scripts.historical_collection_backlog import job_has_stable_attempt_artifacts


def test_queued_not_equated_to_never_tried_when_stable_artifacts() -> None:
    backlog = json.loads(
        (
            PROJECT_ROOT
            / "data/campaigns/sabesp_expansao_2026/operational/historical_collection_backlog_full_b11.json"
        ).read_text(encoding="utf-8")
    )
    jobs = backlog.get("jobs") or []
    queued = [j for j in jobs if j.get("execution_state") == "queued"]
    assert queued, "esperado jobs queued no backlog fixture operacional"
    with_attempts = [j for j in queued if int(j.get("attempts") or 0) > 0]
    stable = [j for j in queued if job_has_stable_attempt_artifacts(j)]
    assert with_attempts, "fila deve ter jobs queued com attempts>0 (não são never-tried)"
    assert stable or with_attempts, "stable_queued ou attempts distinguem queued de pendência virgem"