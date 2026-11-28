"""Testes amostragem anotação (offline)."""

from __future__ import annotations

from modules.datasets.annotation_sampling import (
    allocate_strata,
    finite_population_sample_size,
    stratified_draw,
)


def _row(nid: str, fonte: str, data: str, body: str = "corpo " * 30) -> dict[str, str]:
    return {
        "id": nid,
        "titulo": f"titulo {nid}",
        "noticia": body,
        "fonte": fonte,
        "data": data,
        "url": "",
    }


def test_finite_population_size_1069_e009():
    n = finite_population_sample_size(1069, e=0.09)
    assert 100 <= n <= 115


def test_stratified_draw_reproducible():
    rows = [
        _row(f"id_{i}", "InfoMoney" if i % 2 else "Valor", f"2023-{(i % 12) + 1:02d}-15")
        for i in range(200)
    ]
    a = stratified_draw(rows, n_total=50, seed=42)
    b = stratified_draw(rows, n_total=50, seed=42)
    assert a["news_ids"] == b["news_ids"]
    assert a["n_selected"] == 50


def test_exclude_ids():
    rows = [_row("a1", "G1", "2023-01-01"), _row("b2", "G1", "2023-02-01")]
    out = stratified_draw(rows, n_total=2, seed=1, exclude_ids=frozenset({"a1"}))
    assert "a1" not in out["news_ids"]
    assert len(out["news_ids"]) == 1


def test_allocate_sum():
    by = {f"s{i}": [{"id": str(j)} for j in range(i + 1)] for i in range(5)}
    alloc = allocate_strata(by, 10)
    assert sum(alloc.values()) == 10