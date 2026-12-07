"""Janelas mensais para recoleta histórica."""

from __future__ import annotations

from calendar import monthrange
from datetime import date


def month_windows(start: date, end: date) -> list[tuple[str, str]]:
    windows: list[tuple[str, str]] = []
    y, m = start.year, start.month
    while (y, m) <= (end.year, end.month):
        last = monthrange(y, m)[1]
        w_start = date(y, m, 1)
        w_end = date(y, m, last)
        if w_end >= start and w_start <= end:
            windows.append((max(w_start, start).isoformat(), min(w_end, end).isoformat()))
        m += 1
        if m > 12:
            m = 1
            y += 1
    return windows


def month_window_count(since: str, until: str) -> int:
    return len(month_windows(date.fromisoformat(since[:10]), date.fromisoformat(until[:10])))