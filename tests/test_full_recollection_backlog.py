"""Fila full_recollection_b11 — contagem e proteção."""

from __future__ import annotations

from modules.scrapers.campaign.time_windows import month_window_count
from modules.scrapers.scripts.historical_collection_backlog import generate_full_recollection_jobs


def test_full_recollection_has_266_jobs_and_784_cells() -> None:
    payload = generate_full_recollection_jobs(
        collection_round="full_recollection_test",
        campaign_revision="test",
        sources=None,
        run_stamp="20990101",
    )
    jobs = payload["jobs"]
    assert len(jobs) == 266
    total_cells = sum(int(j["cells_targeted"]) for j in jobs)
    assert total_cells == 784
    q2_2022 = next(j for j in jobs if j["job_id"].startswith("infomoney::2022-Q2::"))
    assert q2_2022["cells_targeted"] == 2


def test_month_window_count_q2_2022_partial() -> None:
    assert month_window_count("2022-05-02", "2022-06-30") == 2

