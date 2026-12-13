"""Catálogo anual IPE (dados.cvm.gov.br) — índice por CNPJ."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import zipfile
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Iterator, Sequence

from modules.scrapers.core.http import fetch_get

_CVM_PACKAGE = "cia_aberta-doc-ipe"
_CKAN = f"https://dados.cvm.gov.br/api/3/action/package_show?id={_CVM_PACKAGE}"
_YEAR_IN_URL = re.compile(r"ipe_cia_aberta_(\d{4})\.zip", re.I)
_IPE_REQUIRED_COLUMNS = (
    "CNPJ_Companhia",
    "Data_Entrega",
    "Link_Download",
    "Protocolo_Entrega",
    "Versao",
    "Categoria",
    "Assunto",
)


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
    species: str
    subject: str
    delivery_date: str
    presentation_type: str
    protocol: str
    version: str
    download_url: str
    source_year: int

    @property
    def stable_id(self) -> str:
        proto = re.sub(r"\D", "", self.protocol) or self.download_url
        ver = self.version.strip() or "0"
        return f"ipe_{proto}_{ver}"


def list_ipe_zip_resources(
    *,
    timeout: float = 60.0,
    cache_dir: Path | None = None,
    catalog_fetch_mode: str = "refresh",
) -> list[IpeZipResource]:
    """catalog_fetch_mode: replay (só manifesto local) ou refresh (consulta CKAN)."""
    if cache_dir is not None:
        manifest = cache_dir / "ckan_catalog.json"
        if catalog_fetch_mode == "replay":
            if not manifest.is_file():
                raise FileNotFoundError(
                    f"replay exige {manifest.relative_to(cache_dir.parent) if cache_dir else manifest}"
                )
            cached = json.loads(manifest.read_text(encoding="utf-8"))
            return [
                IpeZipResource(year=int(item["year"]), url=item["url"], name=item.get("name", ""))
                for item in cached.get("resources", [])
            ]
        if manifest.is_file() and catalog_fetch_mode != "refresh":
            try:
                cached = json.loads(manifest.read_text(encoding="utf-8"))
                return [
                    IpeZipResource(year=int(item["year"]), url=item["url"], name=item.get("name", ""))
                    for item in cached.get("resources", [])
                ]
            except (json.JSONDecodeError, KeyError, TypeError, ValueError):
                pass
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
    resources = sorted(resources, key=lambda r: r.year)
    if cache_dir is not None:
        cache_dir.mkdir(parents=True, exist_ok=True)
        manifest.write_text(
            json.dumps(
                {
                    "fetched_at": datetime.now(timezone.utc).isoformat(),
                    "resources": [{"year": r.year, "url": r.url, "name": r.name} for r in resources],
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
    return resources


def _normalize_cnpj(value: str) -> str:
    return re.sub(r"\D", "", value or "")


def _atomic_write(path: Path, payload: bytes) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(payload)
    tmp.replace(path)


def _cache_zip(cache_dir: Path, resource: IpeZipResource, *, timeout: float) -> Path:
    cache_dir.mkdir(parents=True, exist_ok=True)
    target = cache_dir / f"ipe_cia_aberta_{resource.year}.zip"
    meta_path = cache_dir / f"ipe_cia_aberta_{resource.year}.zip.meta.json"
    if target.is_file() and target.stat().st_size > 0 and meta_path.is_file():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            expected = str(meta.get("sha256", ""))
            if expected:
                digest = hashlib.sha256(target.read_bytes()).hexdigest()
                if digest == expected:
                    return target
        except (json.JSONDecodeError, OSError):
            pass
        target.unlink(missing_ok=True)
        meta_path.unlink(missing_ok=True)
    response = fetch_get(resource.url, timeout=timeout)
    payload = bytes(response.content)
    digest = hashlib.sha256(payload).hexdigest()
    _atomic_write(target, payload)
    meta_path.write_text(
        json.dumps(
            {
                "url": resource.url,
                "sha256": digest,
                "fetched_at": datetime.now(timezone.utc).isoformat(),
                "size": len(payload),
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    return target


def _read_ipe_csv(zip_path: Path) -> csv.DictReader | None:
    with zipfile.ZipFile(zip_path) as archive:
        csv_names = [n for n in archive.namelist() if n.lower().endswith(".csv")]
        if not csv_names:
            return None
        preferred = [name for name in csv_names if "ipe_cia_aberta" in name.lower()]
        csv_name = sorted(preferred or csv_names, key=len)[0]
        raw = archive.read(csv_name).decode("latin-1", errors="replace")
    reader = csv.DictReader(io.StringIO(raw), delimiter=";")
    if not reader.fieldnames:
        return None
    missing = [c for c in _IPE_REQUIRED_COLUMNS if c not in reader.fieldnames]
    if missing:
        raise ValueError(f"colunas IPE ausentes: {missing}")
    return reader


def iter_ipe_documents(
    *,
    cnpj: str,
    since: date,
    until: date,
    cache_dir: Path,
    timeout: float = 120.0,
    years: Sequence[int] | None = None,
    zip_resources: Sequence[IpeZipResource] | None = None,
) -> Iterator[IpeDocumentRef]:
    target_cnpj = _normalize_cnpj(cnpj)
    resources = list(zip_resources or list_ipe_zip_resources(timeout=timeout, cache_dir=cache_dir))
    needed_years = set(range(since.year - 1, until.year + 2))
    if years is not None:
        needed_years &= set(years)
    for resource in resources:
        if resource.year not in needed_years:
            continue
        zip_path = _cache_zip(cache_dir, resource, timeout=timeout)
        try:
            reader = _read_ipe_csv(zip_path)
        except (zipfile.BadZipFile, ValueError) as exc:
            raise RuntimeError(f"zip IPE inválido {resource.year}: {exc}") from exc
        if reader is None:
            continue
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
                species=str(row.get("Especie", "")),
                subject=str(row.get("Assunto", "")),
                delivery_date=delivery,
                presentation_type=str(row.get("Tipo_Apresentacao", "")),
                protocol=str(row.get("Protocolo_Entrega", "")),
                version=str(row.get("Versao", "")),
                download_url=link,
                source_year=resource.year,
            )


@dataclass(frozen=True)
class PersistRawResult:
    path: Path
    raw_sha256: str
    version_suffix: str


def persist_raw_bytes(
    cache_dir: Path,
    *,
    stable_id: str,
    payload: bytes,
    source_url: str = "",
    file_extension: str = ".pdf",
) -> PersistRawResult:
    ext = file_extension if str(file_extension).startswith(".") else f".{file_extension}"
    subdir = "pdfs" if ext == ".pdf" else f"snapshots{ext}"
    folder = cache_dir / subdir
    folder.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r"[^\w.-]+", "_", stable_id)[:96]
    digest = hashlib.sha256(payload).hexdigest()
    base = folder / safe
    base.mkdir(parents=True, exist_ok=True)
    index_path = base / "versions.jsonl"
    existing_version = ""
    if index_path.is_file():
        for line in index_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if row.get("sha256") == digest:
                existing_version = str(row.get("file", ""))
                break
    if existing_version:
        cached_path = base / existing_version
        if cached_path.is_file():
            on_disk = hashlib.sha256(cached_path.read_bytes()).hexdigest()
            if on_disk == digest:
                return PersistRawResult(
                    path=cached_path,
                    raw_sha256=digest,
                    version_suffix="",
                )
    suffix = digest[:12]
    filename = f"{suffix}{ext}"
    target = base / filename
    if not target.is_file():
        _atomic_write(target, payload)
    with index_path.open("a", encoding="utf-8") as handle:
        handle.write(
            json.dumps(
                {
                    "sha256": digest,
                    "file": filename,
                    "source_url": source_url[:500],
                    "stored_at": datetime.now(timezone.utc).isoformat(),
                },
                ensure_ascii=False,
            )
            + "\n"
        )
    return PersistRawResult(path=target, raw_sha256=digest, version_suffix=suffix)