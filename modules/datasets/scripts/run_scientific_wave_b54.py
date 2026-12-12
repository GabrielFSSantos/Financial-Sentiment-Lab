#!/usr/bin/env python3
"""Onda B.54 — execução histórica em escala (wrapper B51/B52/B53).

Os defaults de predecessor/inventário valem só para a própria B54; outras ondas
(``--wave B57`` etc.) usam o predecessor explícito ou o default do runner B51.
"""

from __future__ import annotations

import sys

_DEFAULT_WAVE = "B54"
_B54_ONLY_DEFAULTS = (
    ("--predecessor-stamp", "20261211_012000"),
    ("--reuse-inventory-stamp", "20261210_223000"),
)


def _has_opt(argv: list[str], name: str) -> bool:
    prefix = f"{name}="
    return any(a == name or str(a).startswith(prefix) for a in argv)


def _opt_value(argv: list[str], name: str) -> str | None:
    prefix = f"{name}="
    for idx, arg in enumerate(argv):
        if arg == name and idx + 1 < len(argv):
            return argv[idx + 1]
        if str(arg).startswith(prefix):
            return str(arg)[len(prefix) :]
    return None


def _merged_argv() -> list[str]:
    extra = list(sys.argv[1:])
    if not _has_opt(extra, "--wave"):
        extra.extend(["--wave", _DEFAULT_WAVE])
    wave = (_opt_value(extra, "--wave") or _DEFAULT_WAVE).upper()
    if wave == _DEFAULT_WAVE:
        for key, val in _B54_ONLY_DEFAULTS:
            if not _has_opt(extra, key):
                extra.extend([key, val])
    return [sys.argv[0], *extra]


if __name__ == "__main__":
    sys.argv = _merged_argv()
    from modules.datasets.scripts.run_scientific_wave_b51 import main

    raise SystemExit(main())
