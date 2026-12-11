#!/usr/bin/env python3
"""Onda B.54 — execução histórica em escala (wrapper B51/B52/B53)."""

from __future__ import annotations

import sys

_DEFAULTS = (
    ("--wave", "B54"),
    ("--predecessor-stamp", "20261211_012000"),
    ("--reuse-inventory-stamp", "20261210_223000"),
)


def _has_opt(argv: list[str], name: str) -> bool:
    prefix = f"{name}="
    return any(a == name or str(a).startswith(prefix) for a in argv)


def _merged_argv() -> list[str]:
    extra = list(sys.argv[1:])
    for key, val in _DEFAULTS:
        if not _has_opt(extra, key):
            extra.extend([key, val])
    return [sys.argv[0], *extra]


if __name__ == "__main__":
    sys.argv = _merged_argv()
    from modules.datasets.scripts.run_scientific_wave_b51 import main

    raise SystemExit(main())