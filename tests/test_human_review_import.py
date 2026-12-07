"""Importação e contratos do instrumento de revisão humana."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from modules.scrapers.human_review.contracts import completion_state

ROOT = Path(__file__).resolve().parents[1]


def _run_import(payload: dict, manifest_rel: str, tmp: Path) -> subprocess.CompletedProcess:
    inp = tmp / "responses.json"
    out = tmp / "report.json"
    inp.write_text(json.dumps(payload), encoding="utf-8")
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "modules.scrapers.scripts.import_human_review_responses",
            "--responses",
            str(inp),
            "--instrument-manifest",
            manifest_rel,
            "--out",
            str(out),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )


@pytest.fixture(scope="module")
def instrument_manifest() -> dict:
    rel = "docs/research_trail/human_review_instrument_manifest_b10_20261207.json"
    path = ROOT / rel
    if not path.is_file():
        pytest.skip("gere o instrumento B.10 antes deste teste")
    return json.loads(path.read_text(encoding="utf-8"))


def test_family_judgment_complete(instrument_manifest: dict, tmp_path: Path) -> None:
    fam = next(t for t in instrument_manifest["tasks"] if t.get("task_kind") == "cvm_ri_family_pair")
    tid = fam["task_id"]
    if fam.get("binding_state") not in {"family_binding_ok", "exact_frozen_hash"}:
        pytest.skip("família sem vínculo utilizável no manifesto atual")
    proc = _run_import(
        {
            "responses": [
                {
                    "id": tid,
                    "protocol": instrument_manifest["protocol_version"],
                    "instrument": instrument_manifest["instrument_version"],
                    "task_kind": "cvm_ri_family_pair",
                    "family_judgment": "mirror",
                    "notes": "synthetic",
                }
            ]
        },
        "docs/research_trail/human_review_instrument_manifest_b10_20261207.json",
        tmp_path,
    )
    report = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))
    assert proc.returncode == 0, proc.stderr
    row = report["records"][0]
    assert row["responses"]["family_judgment"] == "mirror"
    assert row["state"] == "complete"


def test_reject_unknown_task(instrument_manifest: dict, tmp_path: Path) -> None:
    proc = _run_import(
        {
            "responses": [
                {
                    "id": "task_unknown_xyz",
                    "protocol": instrument_manifest["protocol_version"],
                    "instrument": instrument_manifest["instrument_version"],
                    "task_kind": "editorial_standard",
                    "identity_confirmed": "sim",
                }
            ]
        },
        "docs/research_trail/human_review_instrument_manifest_b10_20261207.json",
        tmp_path,
    )
    assert proc.returncode == 2
    report = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))
    assert report["n_errors"] >= 1


def test_completion_state_editorial_requires_pertinence() -> None:
    assert (
        completion_state(
            task_kind="editorial_standard",
            responses={"identity_confirmed": "sim", "editorial_complete": "completo"},
            bind_state="exact_frozen_hash",
        )
        == "draft"
    )
    assert (
        completion_state(
            task_kind="editorial_standard",
            responses={
                "identity_confirmed": "sim",
                "editorial_complete": "completo",
                "pertinence": "substantiva",
            },
            bind_state="exact_frozen_hash",
        )
        == "complete"
    )