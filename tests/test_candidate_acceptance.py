"""Testes de aceitação — unitários (fixtures) e opcional build real."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from modules.datasets.candidate_acceptance import (
    SCHEMA_VERSION,
    audit_candidate_build,
    build_acceptance_report,
    write_entity_relations_sidecar,
    _verify_csv_jsonl_alignment,
    _verify_manifest_hashes,
)

FINAL_BUILD = (
    Path(__file__).resolve().parents[1]
    / "data/campaigns/sabesp_scraper_validation/datasets/candidates/20261202_final_exec"
)


def _minimal_build(tmp_path: Path, *, corrupt_hash: bool = False, drop_id: bool = False) -> Path:
    build = tmp_path / "mini_build"
    (build / "consolidated").mkdir(parents=True)
    (build / "incremental").mkdir()
    (build / "dataset").mkdir()
    official_id = "o1"
    inc_id = "n1"
    csv_header = "id,data,empresa,setor,ticker,titulo,noticia,fonte,url\n"
    con_csv = (
        csv_header
        + f"{official_id},2022-01-01,Sabesp,Saneamento,SBSP3,T1,Corpo longo oficial Sabesp tarifas saneamento.,Fonte,https://ex.com/o\n"
        + f"{inc_id},2022-02-01,Sabesp,Saneamento,SBSP3,T2,Novo corpo longo sobre investimentos Sabesp no estado.,G1,https://ex.com/n\n"
    )
    (build / "consolidated" / "corpus_candidate_consolidated_v1.csv").write_text(con_csv, encoding="utf-8")
    con_rows = [
        {
            "id": official_id,
            "data": "2022-01-01",
            "empresa": "Sabesp",
            "setor": "Saneamento",
            "ticker": "SBSP3",
            "titulo": "T1",
            "noticia": "Corpo longo oficial Sabesp tarifas saneamento.",
            "fonte": "Fonte",
            "url": "https://ex.com/o",
        },
        {
            "id": inc_id,
            "data": "2022-02-01",
            "empresa": "Sabesp",
            "setor": "Saneamento",
            "ticker": "SBSP3",
            "titulo": "T2",
            "noticia": "Novo corpo longo sobre investimentos Sabesp no estado.",
            "fonte": "G1",
            "url": "https://ex.com/n",
        },
    ]
    if drop_id:
        con_rows[1]["titulo"] = "T2 ALTERADO"
    (build / "consolidated" / "corpus_candidate_consolidated_v1.jsonl").write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in con_rows) + "\n",
        encoding="utf-8",
    )
    (build / "incremental" / "corpus_incremental_v1.csv").write_text(
        csv_header + f"{inc_id},2022-02-01,Sabesp,Saneamento,SBSP3,T2,Novo corpo longo sobre investimentos Sabesp no estado.,G1,https://ex.com/n\n",
        encoding="utf-8",
    )
    ds = [
        {
            "article_id": r["id"],
            "legacy_id": r["id"],
            "title": r["titulo"],
            "body_clean": r["noticia"],
            "source": r["fonte"],
            "published_at": r["data"],
            "original_url": r["url"],
        }
        for r in con_rows
    ]
    (build / "dataset" / "dataset_candidate_v1.jsonl").write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in ds) + "\n",
        encoding="utf-8",
    )
    (build / "quarantine.jsonl").write_text(
        json.dumps({"id": "q1", "quarantine_reason": "eligibility"}) + "\n",
        encoding="utf-8",
    )
    (build / "decision_ledger.jsonl").write_text(
        json.dumps({"layer": "consolidated", "decision": "include"}) + "\n",
        encoding="utf-8",
    )
    (build / "revisions_parallel.jsonl").write_text("", encoding="utf-8")
    (build / "duplicates_content.jsonl").write_text("", encoding="utf-8")
    import hashlib

    def sha(p: Path) -> str:
        return hashlib.sha256(p.read_bytes()).hexdigest()

    hashes = {
        "consolidated_csv_sha256": sha(build / "consolidated" / "corpus_candidate_consolidated_v1.csv"),
        "incremental_csv_sha256": sha(build / "incremental" / "corpus_incremental_v1.csv"),
        "dataset_jsonl_sha256": sha(build / "dataset" / "dataset_candidate_v1.jsonl"),
    }
    if corrupt_hash:
        hashes["consolidated_csv_sha256"] = "0" * 64
    manifest = {
        "build_id": "mini",
        "n_consolidated": 2,
        "n_incremental": 1,
        "n_quarantine": 1,
        "n_revisions_parallel": 0,
        "hashes": hashes,
    }
    (build / "build_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return build


def test_csv_jsonl_alignment_rejects_text_change() -> None:
    csv = [{"id": "a", "titulo": "T", "noticia": "B", "data": "", "empresa": "", "setor": "", "ticker": "", "fonte": "", "url": ""}]
    jsonl = [{"id": "a", "titulo": "X", "noticia": "B", "data": "", "empresa": "", "setor": "", "ticker": "", "fonte": "", "url": ""}]
    ok, _ = _verify_csv_jsonl_alignment(csv, jsonl)  # type: ignore[arg-type]
    assert ok is False


def test_manifest_hash_mismatch(tmp_path: Path) -> None:
    build = _minimal_build(tmp_path, corrupt_hash=True)
    manifest = json.loads((build / "build_manifest.json").read_text())
    results = _verify_manifest_hashes(manifest, build)
    assert any(not r["ok"] for r in results)


def test_audit_rejects_missing_ledger(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    build = _minimal_build(tmp_path)
    (build / "decision_ledger.jsonl").unlink()
    official = tmp_path / "official.csv"
    official.write_text(
        "id,data,empresa,setor,ticker,titulo,noticia,fonte,url\n"
        "o1,2022-01-01,Sabesp,Saneamento,SBSP3,T1,Corpo longo oficial Sabesp tarifas saneamento.,F,u\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "modules.datasets.candidate_acceptance.resolve_official_corpus_csv",
        lambda **_: official,
    )
    report = audit_candidate_build(build, recovery_path=None, sidecar_dir=tmp_path / "sidecar")
    assert report["ok"] is False


def test_audit_rejects_field_divergence(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    build = _minimal_build(tmp_path, drop_id=True)
    official = tmp_path / "official.csv"
    official.write_text(
        "id,data,empresa,setor,ticker,titulo,noticia,fonte,url\n"
        "o1,2022-01-01,Sabesp,Saneamento,SBSP3,T1,Corpo longo oficial Sabesp tarifas saneamento.,F,u\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "modules.datasets.candidate_acceptance.resolve_official_corpus_csv",
        lambda **_: official,
    )
    official = tmp_path / "official2.csv"
    official.write_text(
        "id,data,empresa,setor,ticker,titulo,noticia,fonte,url\n"
        "o1,2022-01-01,Sabesp,Saneamento,SBSP3,T1,Corpo longo oficial Sabesp tarifas saneamento.,F,u\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "modules.datasets.candidate_acceptance.resolve_official_corpus_csv",
        lambda **_: official,
    )
    report = audit_candidate_build(build, recovery_path=None, sidecar_dir=tmp_path / "sidecar")
    assert report["ok"] is False


def test_entity_relations_sidecar(tmp_path: Path) -> None:
    rows = [
        {
            "id": "x1",
            "titulo": "Sabesp investe",
            "noticia": "A Sabesp anuncia obras de esgoto com receita e tarifas.",
            "url": "https://ex.com/x",
            "fonte": "",
            "data": "",
            "empresa": "",
            "setor": "",
            "ticker": "",
        }
    ]
    meta = write_entity_relations_sidecar(rows, sidecar_dir=tmp_path)
    assert meta["n_documents"] == 1
    assert Path(meta["path"]).is_file()


@pytest.mark.skipif(not FINAL_BUILD.is_dir(), reason="build científico local ausente")
def test_final_exec_acceptance_real_artifacts() -> None:
    report = build_acceptance_report(
        build_id="20261202_final_exec",
        include_matrix=True,
    )
    assert report["candidate_build"]["schema_version"] == SCHEMA_VERSION
    assert report["ok"] is True
    comp = report["candidate_build"]["composition"]
    assert comp["n_consolidated"] == 576
    assert comp["n_incremental_accepted"] == 75
    assert comp["net_document_growth"] == 74
    assert comp["n_official_release"] == 502
    assert comp["n_duplicate_excluded"] == 1


def test_cli_acceptance_smoke() -> None:
    if not FINAL_BUILD.is_dir():
        pytest.skip("build científico local ausente")
    import subprocess
    import sys

    root = Path(__file__).resolve().parents[1]
    proc = subprocess.run(
        [sys.executable, "-m", "modules.datasets", "accept-candidate-build", "--build-id", "20261202_final_exec"],
        cwd=root,
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr