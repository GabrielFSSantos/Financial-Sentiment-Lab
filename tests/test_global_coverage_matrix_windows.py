"""Cobertura nominal vs janela parcial na matriz global."""

from datetime import date

from modules.scrapers.scripts.build_global_coverage_matrix import (
    _attempt_covers_window,
    _consolidate_cell,
    _dates_overlap,
)


def test_partial_week_does_not_count_as_month_complete() -> None:
    attempts = [
        {
            "run_id": "r1",
            "_covers_nominal_window": False,
            "entry": {
                "since": "2023-07-01",
                "until": "2023-07-07",
                "coverage_status": "complete_for_defined_routes",
                "status": "ok",
            },
        }
    ]
    out = _consolidate_cell(attempts, future=False)
    assert out["consolidated_state"] == "partial_window_coverage"


def test_full_month_window_counts_complete() -> None:
    attempts = [
        {
            "run_id": "r1",
            "_covers_nominal_window": True,
            "entry": {
                "since": "2023-07-01",
                "until": "2023-07-31",
                "coverage_status": "complete_for_defined_routes",
                "status": "ok",
            },
        }
    ]
    out = _consolidate_cell(attempts, future=False)
    assert out["consolidated_state"] == "complete_for_defined_routes"


def test_overlap_without_cover() -> None:
    assert _dates_overlap("2023-07-10", "2023-07-20", "2023-07-01", "2023-07-31")
    assert not _attempt_covers_window(
        "2023-07-10", "2023-07-20", "2023-07-01", "2023-07-31"
    )