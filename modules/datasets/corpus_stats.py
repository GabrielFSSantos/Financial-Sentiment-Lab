"""Estatísticas offline do corpus strict (sem contagens fixas em scripts)."""

from __future__ import annotations

from modules.datasets.corpus_quality import read_csv_dicts
from pathlib import Path


def exame_strict_stats(csv_path: Path) -> dict[str, int]:
    rows = read_csv_dicts(csv_path)
    exame = [
        r
        for r in rows
        if "exame" in ((r.get("fonte") or "") + (r.get("url") or "")).lower()
    ]

    def title_only(row: dict[str, str]) -> bool:
        t = (row.get("titulo") or "").strip()
        b = (row.get("noticia") or "").strip()
        return bool(t) and (not b or b == t)

    return {
        "exame_rows": len(exame),
        "exame_title_only": sum(1 for r in exame if title_only(r)),
        "exame_with_body": sum(1 for r in exame if not title_only(r)),
    }