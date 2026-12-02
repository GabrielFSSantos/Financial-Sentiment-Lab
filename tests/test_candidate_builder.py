from pathlib import Path

import pytest

from modules.datasets.candidate_builder import (
    CandidateBuildOptions,
    build_candidate_artifacts,
    build_candidate_collection,
)
from modules.datasets.candidate_closure import assert_safe_for_final_build, default_run_root


def test_build_candidate_with_fixtures(tmp_path: Path) -> None:
    hist = tmp_path / "hist.csv"
    hist.write_text(
        (
            "id,data,empresa,setor,ticker,titulo,noticia,fonte,url\n"
            "h1,2022-01-01,Sabesp,Saneamento,SBSP3,Sabesp investe em obras,"
            "Sabesp anuncia pacote de obras em saneamento no estado com investimentos em esgoto e água."
            ",fonte,https://exemplo.com/a\n"
            "h2,2022-01-02,Sabesp,Saneamento,SBSP3,Sabesp em lista,"
            "Confira cinco ações da carteira recomendada incluindo Sabesp para compra nesta semana."
            ",fonte,https://exemplo.com/watchlist\n"
        ),
        encoding="utf-8",
    )
    official = tmp_path / "official.csv"
    official.write_text(
        (
            "id,data,empresa,setor,ticker,titulo,noticia,fonte,url\n"
            "o1,2022-03-01,Sabesp,Saneamento,SBSP3,Oficial,"
            "Sabesp oficial com corpo substantivo sobre concessão e tarifas."
            ",fonte,https://exemplo.com/official\n"
        ),
        encoding="utf-8",
    )
    raw = tmp_path / "raw"
    raw.mkdir()
    (raw / "g1.csv").write_text(
        (
            "id,data,empresa,setor,ticker,titulo,noticia,fonte,url\n"
            "n1,2022-02-01,Sabesp,Saneamento,SBSP3,Novo,"
            "Sabesp detalha novo contrato de investimentos em esgoto e tratamento."
            ",G1,https://exemplo.com/novo\n"
            "n2,2022-02-02,Sabesp,Saneamento,SBSP3,Oficial,"
            "Sabesp oficial com corpo substantivo sobre concessão e tarifas."
            ",G1,https://exemplo.com/official\n"
        ),
        encoding="utf-8",
    )
    out = tmp_path / "build_partial"
    manifest = build_candidate_collection(
        historical_csv=hist,
        official_csv=official,
        recollect_glob=str(raw / "*.csv"),
        out_dir=out,
        phase="partial",
    )
    assert manifest["n_official"] == 1
    assert manifest["n_consolidated"] >= 2
    assert manifest["n_incremental"] == 1
    assert (out / "consolidated" / "corpus_candidate_consolidated_v1.csv").is_file()
    assert (out / "incremental" / "corpus_incremental_v1.csv").is_file()
    assert (out / "dataset" / "dataset_candidate_v1.jsonl").is_file()
    assert (out / "reconcile_inventory.json").is_file()
    assert manifest["exclusion_counts"].get("incremental_skip_official_url", 0) >= 1


def test_final_build_blocked_when_matrix_active(monkeypatch: pytest.MonkeyPatch) -> None:
    run_root = default_run_root("sabesp_scraper_validation", "test_run")
    lock = run_root / ".run.lock"
    run_root.mkdir(parents=True, exist_ok=True)
    lock.write_text('{"pid": 999999, "run_id": "test_run"}', encoding="utf-8")
    monkeypatch.setattr(
        "modules.datasets.candidate_closure.pid_alive",
        lambda pid: pid == 999999,
    )
    with pytest.raises(RuntimeError, match="build definitivo bloqueado"):
        assert_safe_for_final_build(
            run_root,
            campaign_id="sabesp_scraper_validation",
            run_id="test_run",
            require_matrix_complete=False,
        )
    lock.unlink(missing_ok=True)


def test_counts_ledger(tmp_path: Path) -> None:
    hist = tmp_path / "hist.csv"
    hist.write_text(
        "id,data,empresa,setor,ticker,titulo,noticia,fonte,url\n",
        encoding="utf-8",
    )
    official = tmp_path / "official.csv"
    official.write_text(
        "id,data,empresa,setor,ticker,titulo,noticia,fonte,url\n"
        "o1,2022-03-01,Sabesp,Saneamento,SBSP3,Oficial,Corpo longo oficial sobre Sabesp e tarifas.,f,https://ex.com/o\n",
        encoding="utf-8",
    )
    raw = tmp_path / "raw"
    raw.mkdir()
    (raw / "r.csv").write_text(
        "id,data,empresa,setor,ticker,titulo,noticia,fonte,url\n"
        "r1,2022-04-01,Sabesp,Saneamento,SBSP3,Só título,Só título,Exame,https://ex.com/title\n",
        encoding="utf-8",
    )
    out = tmp_path / "out"
    manifest = build_candidate_artifacts(
        CandidateBuildOptions(
            historical_csv=hist,
            official_csv=official,
            recollect_glob=str(raw / "*.csv"),
            out_dir=out,
        )
    )
    assert manifest["n_quarantine"] >= 1
    exc = manifest["exclusion_counts"]
    assert exc.get("incremental_title_only", 0) + exc.get("incremental_quality_gate", 0) >= 1