"""Distribuição mensal de matrix_summary em recuperação complementar."""

from __future__ import annotations

from modules.scrapers.campaign.complementary_discovery import (
    complementary_matrix_entries_from_rows,
    complementary_matrix_summary_payload,
)


def test_two_documents_different_months_sum_added_rows_two() -> None:
    rows = [
        {"data": "2025-07-26", "id": "a1"},
        {"data": "2026-03-20", "id": "a2"},
    ]
    entries = complementary_matrix_entries_from_rows(
        site_key="agencia_brasil",
        rows=rows,
        index_window_since="2025-07-01",
        index_window_until="2026-03-31",
    )
    assert sum(int(e["added_rows"]) for e in entries) == 2
    assert len(entries) == 2
    months = {e["since"][:7] for e in entries}
    assert months == {"2025-07", "2026-03"}


def test_same_month_two_urls_aggregate_added_rows() -> None:
    rows = [
        {"data": "2025-07-10", "id": "a1"},
        {"data": "2025-07-20", "id": "a2"},
    ]
    entries = complementary_matrix_entries_from_rows(
        site_key="agencia_brasil",
        rows=rows,
        index_window_since="2025-07-01",
        index_window_until="2025-07-31",
    )
    assert len(entries) == 1
    assert entries[0]["added_rows"] == 2


def test_zero_eligible_no_month_cells() -> None:
    payload = complementary_matrix_summary_payload(
        site_key="agencia_brasil",
        eligible_rows=[],
        index_window_since="2025-07-01",
        index_window_until="2026-03-31",
        complementary_metrics={"urls_supplied": 0, "urls_eligible": 0, "urls_blocked": 0},
    )
    assert payload["entries"] == []
    assert payload["cells_planned"] == 1


def test_out_of_window_publication_excluded() -> None:
    rows = [{"data": "2024-01-15", "id": "old"}]
    entries = complementary_matrix_entries_from_rows(
        site_key="agencia_brasil",
        rows=rows,
        index_window_since="2025-07-01",
        index_window_until="2026-03-31",
    )
    assert entries == []