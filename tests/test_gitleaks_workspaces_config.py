"""Contrato gitleaks: allowlist de fingerprints não mascara segredos sintéticos."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

def _resolve_gitleaks_config() -> Path | None:
    env = os.environ.get("GITLEAKS_CONFIG")
    if env:
        path = Path(env)
        if path.is_file():
            return path
    bundled = Path(__file__).resolve().parents[1] / "configs/security/gitleaks_allowlist.toml"
    return bundled if bundled.is_file() else None


@pytest.mark.skipif(shutil.which("gitleaks") is None, reason="gitleaks ausente no PATH")
def test_gitleaks_still_detects_synthetic_api_key() -> None:
    config = _resolve_gitleaks_config()
    if config is None:
        pytest.skip("GITLEAKS_CONFIG / config padrão ausente")

    with tempfile.TemporaryDirectory(prefix="fsl-gitleaks-") as tmp:
        leak_file = Path(tmp) / "credentials.env"
        leak_file.write_text(
            "OPENAI_API_KEY=sk-proj-synthetic-leak-b58-close-must-fail-gitleaks\n",
            encoding="utf-8",
        )
        proc = subprocess.run(
            [
                "gitleaks",
                "detect",
                "--no-banner",
                "--no-git",
                "--source",
                tmp,
                "--config",
                str(config),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 1, proc.stdout + proc.stderr