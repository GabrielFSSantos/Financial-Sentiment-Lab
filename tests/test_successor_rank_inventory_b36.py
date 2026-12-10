"""Ordenação de runs sucessores — Onda B.36."""

from __future__ import annotations

from modules.scrapers.recollection.inventory import _successor_rank


def test_wave_numeric_ordering_b18_b36() -> None:
    low = _successor_rank("wave_cand_x_succ_b17_20261208")
    mid = _successor_rank("wave_cand_x_succ_b18_20261208")
    high = _successor_rank("wave_complementary_ab_2022q2_b34_20261209_succ_b36_20261209")
    assert low < mid < high


def test_b34_predecessor_ranked_below_b36_successor() -> None:
    b34 = _successor_rank("wave_complementary_ab_2022q2_b34_20261209")
    b36 = _successor_rank("wave_complementary_ab_2022q2_b34_20261209_succ_b36_20261209")
    assert b34 < b36


def test_same_stamp_tie_break_lexical_on_full_run_id() -> None:
    a = _successor_rank("plain_run_without_suffix")
    b = _successor_rank("other_plain_run")
    assert a[0] == b[0] == 0
    assert a != b