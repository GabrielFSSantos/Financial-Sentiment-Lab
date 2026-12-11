#!/usr/bin/env python3
"""Onda B.52 — retomada segura B.51 (wrapper; lógica em run_scientific_wave_b51)."""

from __future__ import annotations

import sys

_DEFAULTS = (
    "--wave",
    "B52",
    "--predecessor-stamp",
    "20261210_223000",
    "--reuse-inventory-stamp",
    "20261210_223000",
    "--date-stamp",
    "20261210_233000",
)


def _merged_argv() -> list[str]:
    extra = sys.argv[1:]
    has_stamp = any(
        opt == "--date-stamp" or str(opt).startswith("--date-stamp=") for opt in extra
    )
    base = list(_DEFAULTS)
    if has_stamp:
        base = [o for o in base if o != "--date-stamp" and o != "20261210_233000"]
    return [sys.argv[0], *base, *extra]


if __name__ == "__main__":
    sys.argv = _merged_argv()
    from modules.datasets.scripts.run_scientific_wave_b51 import main

    raise SystemExit(main())