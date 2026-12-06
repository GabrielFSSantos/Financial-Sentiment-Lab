"""Catálogo IPE — filtro por CNPJ em ZIP local."""

import csv
import io
import zipfile
from datetime import date
from pathlib import Path

from modules.scrapers.core.cvm_ipe_catalog import iter_ipe_documents


def test_iter_ipe_documents_filters_cnpj_and_window(tmp_path, monkeypatch):
    csv_body = io.StringIO()
    writer = csv.DictWriter(
        csv_body,
        fieldnames=[
            "CNPJ_Companhia",
            "Nome_Companhia",
            "Codigo_CVM",
            "Data_Referencia",
            "Categoria",
            "Tipo",
            "Especie",
            "Assunto",
            "Data_Entrega",
            "Tipo_Apresentacao",
            "Protocolo_Entrega",
            "Versao",
            "Link_Download",
        ],
        delimiter=";",
    )
    writer.writeheader()
    writer.writerow(
        {
            "CNPJ_Companhia": "43.776.517/0001-80",
            "Nome_Companhia": "SABESP",
            "Codigo_CVM": "12345",
            "Data_Referencia": "2024-03-31",
            "Categoria": "Assembleia",
            "Tipo": "IPE",
            "Especie": "",
            "Assunto": "AGO",
            "Data_Entrega": "2024-04-10",
            "Tipo_Apresentacao": "",
            "Protocolo_Entrega": "999001",
            "Versao": "1",
            "Link_Download": "https://example.test/doc.pdf",
        }
    )
    zip_path = tmp_path / "ipe_cia_aberta_2024.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr("ipe_cia_aberta_2024.csv", csv_body.getvalue())

    class FakeResource:
        year = 2024
        url = "https://example.test/ipe_cia_aberta_2024.zip"
        name = "2024"

    monkeypatch.setattr(
        "modules.scrapers.core.cvm_ipe_catalog.list_ipe_zip_resources",
        lambda timeout=60.0, cache_dir=None: [FakeResource()],
    )

    def fake_cache(cache_dir: Path, resource, timeout=120.0):
        return zip_path

    monkeypatch.setattr(
        "modules.scrapers.core.cvm_ipe_catalog._cache_zip",
        fake_cache,
    )

    docs = list(
        iter_ipe_documents(
            cnpj="43.776.517/0001-80",
            since=date(2024, 4, 1),
            until=date(2024, 4, 30),
            cache_dir=tmp_path,
        )
    )
    assert len(docs) == 1
    assert docs[0].protocol == "999001"