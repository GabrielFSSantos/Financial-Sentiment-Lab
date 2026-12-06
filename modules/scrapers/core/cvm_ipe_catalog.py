"""Catálogo anual IPE (dados.cvm.gov.br) — índice por CNPJ."""

from __future__ import annotations

import csv
import io
import json
import re
import zipfile
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Iterator
from modules.scrapers.core.http import fetch_get

_CVM_PACKAGE = "cia_aberta-doc-ipe"
_CKAN = f"https://dados.cvm.gov.br/api/3/action/package_show?id={_CVM_PACKAGE}"
_YEAR_IN_URL = re.compile(r"ipe_cia_aberta_(\d{4})\.zip", re.I)


@dataclass(frozen=True)
class IpeZipResource:
    year: int
    url: str
    name: str


@dataclass(frozen=True)
class IpeDocumentRef:
    cnpj: str
    company_name: str
    cvm_code: str
    reference_date: str
    category: str
    doc_type: str
    subject: str
    delivery_date: str
    protocol: str
    version: str
    download_url: str
    source_year: int

    @property
    def stable_id(self) -> str:
        proto = re.sub(r"\D", "", self.protocol) or self.download_url
        ver = self.version.strip() or "0"
        return f"ipe_{proto}_{ver}"


def list_ipe_zip_resources(*, timeout: float = 60.0) -> list[IpeZipResource]:
    payload = json.loads(fetch_get(_CKAN, timeout=timeout).text)
    result = payload.get("result") if isinstance(payload, dict) else None
    resources: list[IpeZipResource] = []
    if not isinstance(result, dict):
        return resources
    for item in result.get("resources") or []:
        if not isinstance(item, dict):
            continue
        if str(item.get("format", "")).upper() != "ZIP":
            continue
        url = str(item.get("url", "")).strip()
        match = _YEAR_IN_URL.search(url)
        if not match:
            continue
        year = int(match.group(1))
        resources.append(IpeZipResource(year=year, url=url, name=str(item.get("name", ""))))
    return sorted(resources, key=lambda r: r.year)


def _normalize_cnpj(value: str) -> str:
    return re.sub(r"\D", "", value or "")


def _cache_zip(cache_dir: Path, resource: IpeZipResource, *, timeout: float) -> Path:
    cache_dir.mkdir(parents=True, exist_ok=True)
    target = cache_dir / f"ipe_cia_aberta_{resource.year}.zip"
    if target.is_file() and target.stat().st_size > 0:
        return target
    response = fetch_get(resource.url, timeout=timeout)
    target.write_bytes(response.content)
    return target


def iter_ipe_documents(
    *,
    cnpj: str,
    since: date,
    until: date,
    cache_dir: Path,
    timeout: float = 120.0,
    years: Sequence[int] | None = None,
) -> Iterator[IpeDocumentRef]:
    target_cnpj = _normalize_cnpj(cnpj)
    for resource in list_ipe_zip_resources(timeout=timeout):
        if years and resource.year not in years:
            if resource.year < since.year or resource.year > until.year:
                continue
        if resource.year < since.year - 1 or resource.year > until.year + 1:
            continue
        zip_path = _cache_zip(cache_dir, resource, timeout=timeout)
        with zipfile.ZipFile(zip_path) as archive:
            csv_name = next(
                (n for n in archive.namelist() if n.lower().endswith(".csv")),
                "",
            )
            if not csv_name:
                continue
            raw = archive.read(csv_name).decode("latin-1", errors="replace")
        reader = csv.DictReader(io.StringIO(raw), delimiter=";")
        for row in reader:
            row_cnpj = _normalize_cnpj(row.get("CNPJ_Companhia", ""))
            if row_cnpj != target_cnpj:
                continue
            delivery = str(row.get("Data_Entrega", ""))[:10]
            if not delivery:
                continue
            try:
                delivery_d = date.fromisoformat(delivery)
            except ValueError:
                continue
            if delivery_d < since or delivery_d > until:
                continue
            link = str(row.get("Link_Download", "")).strip()
            if not link:
                continue
            yield IpeDocumentRef(
                cnpj=row.get("CNPJ_Companhia", ""),
                company_name=str(row.get("Nome_Companhia", "")),
                cvm_code=str(row.get("Codigo_CVM", "")),
                reference_date=str(row.get("Data_Referencia", ""))[:10],
                category=str(row.get("Categoria", "")),
                doc_type=str(row.get("Tipo", "")),
                subject=str(row.get("Assunto", "")),
                delivery_date=delivery,
                protocol=str(row.get("Protocolo_Entrega", "")),
                version=str(row.get("Versao", "")),
                download_url=link,
                source_year=resource.year,
            )


def persist_raw_bytes(
    cache_dir: Path,
    *,
    stable_id: str,
    payload: bytes,
) -> Path:
    folder = cache_dir / "pdfs"
    folder.mkdir(parents=True, exist_ok=True)
    name = re.sub(r"[^\w.-]+", "_", stable_id)[:120]
    path = folder / f"{name}.pdf"
    if not path.is_file():
        path.write_bytes(payload)
    return path