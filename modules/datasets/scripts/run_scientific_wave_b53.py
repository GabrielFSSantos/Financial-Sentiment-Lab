#!/usr/bin/env python3
"""Onda B.53 — identidade de jobs + higiene de gate (wrapper B51/B52)."""

from __future__ import annotations

import sys

_DEFAULTS = (
    "--wave",
    "B53",
    "--predecessor-stamp",
    "20261210_233000",
    "--reuse-inventory-stamp",
    "20261210_223000",
)


def _has_opt(argv: list[str], name: str) -> bool:
    prefix = f"{name}="
    return any(a == name or str(a).startswith(prefix) for a in argv)


def _merged_argv() -> list[str]:
    extra = list(sys.argv[1:])
    if not _has_opt(extra, "--wave"):
        extra = ["--wave", "B53", *extra]
    if not _has_opt(extra, "--predecessor-stamp"):
        extra.extend(["--predecessor-stamp", "20261210_233000"])
    if not _has_opt(extra, "--reuse-inventory-stamp"):
        extra.extend(["--reuse-inventory-stamp", "20261210_223000"])
    return [sys.argv[0], *extra]


if __name__ == "__main__":
    sys.argv = _merged_argv()
    from modules.datasets.scripts.run_scientific_wave_b51 import main

    raise SystemExit(main())