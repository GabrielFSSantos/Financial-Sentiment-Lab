"""Auditoria de CSV de run."""

from pathlib import Path

from modules.scrapers.campaign.csv_run_audit import audit_csv_file
from modules.scrapers.schema.csv import write_csv


def test_multiline_body_counts_one_record(tmp_path: Path) -> None:
    path = tmp_path / "t.csv"
    body = "Linha 1\nLinha 2 com vírgula, aqui"
    write_csv(
        path,
        [
            {
                "id": "x_1",
                "data": "2023-04-15",
                "empresa": "Sabesp",
                "setor": "saneamento",
                "ticker": "SBSP3",
                "titulo": "T",
                "noticia": body,
                "fonte": "infomoney",
                "url": "https://example.com/a",
            }
        ],
    )
    rep = audit_csv_file(path, window_since="2023-04-01", window_until="2023-06-30")
    assert rep["logical_records"] == 1
    assert rep["physical_lines_nonempty"] >= 2
    assert rep["distinct_ids"] == 1


def test_header_only_csv(tmp_path: Path) -> None:
    path = tmp_path / "empty.csv"
    path.write_text("id,data,empresa,setor,ticker,titulo,noticia,fonte,url\n", encoding="utf-8")
    rep = audit_csv_file(path)
    assert rep["logical_records"] == 0