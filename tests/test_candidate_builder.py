from pathlib import Path

from modules.datasets.candidate_builder import build_candidate_collection


def test_build_candidate_with_fixtures(tmp_path: Path) -> None:
    hist = tmp_path / "hist.csv"
    hist.write_text(
        "id,data,empresa,setor,ticker,titulo,noticia,fonte,url\n"
        "h1,2022-01-01,Sabesp,Saneamento,SBSP3,T,H,fonte,https://exemplo.com/a\n",
        encoding="utf-8",
    )
    raw = tmp_path / "raw"
    raw.mkdir()
    (raw / "g1.csv").write_text(
        "id,data,empresa,setor,ticker,titulo,noticia,fonte,url\n"
        "n1,2022-02-01,Sabesp,Saneamento,SBSP3,Novo,T novo com corpo longo sobre saneamento.,G1,https://exemplo.com/novo\n",
        encoding="utf-8",
    )
    out = tmp_path / "out"
    manifest = build_candidate_collection(
        historical_csv=hist,
        official_csv=None,
        recollect_glob=str(raw / "*.csv"),
        out_dir=out,
    )
    assert manifest["n_accepted"] >= 1
    assert (out / "corpus_candidate_v1.csv").is_file()
    assert (out / "reconcile_inventory.json").is_file()