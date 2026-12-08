"""Recuperação direcionada CVM — contrato offline (cache local)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from modules.scrapers import PROJECT_ROOT


def test_directed_recovery_984465_from_cache_without_network() -> None:
    cache_pdf = (
        PROJECT_ROOT
        / "outputs/campaigns/sabesp_expansao_2026/cache/cvm_ipe/pdfs/"
        "ipe_01444324052022020447050828_2/fd9c08d1e026.pdf"
    )
    if not cache_pdf.is_file():
        return
    out = PROJECT_ROOT / "outputs/_pytest_cvm/directed_984465_test.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        sys.executable,
        "-m",
        "modules.scrapers.scripts.run_cvm_directed_protocol_recovery",
        "--skip-network",
        "--use-cache-bytes",
        str(cache_pdf),
        "--json-out",
        str(out),
    ]
    proc = subprocess.run(cmd, cwd=PROJECT_ROOT, capture_output=True, text=True, timeout=120)
    assert proc.returncode == 0, proc.stderr or proc.stdout
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["directed_eligible"] is True
    assert payload["documental_text_len"] >= 200