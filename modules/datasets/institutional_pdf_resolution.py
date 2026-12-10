"""Resolução determinística de PDFs institucionais (fila B.39 / inventário)."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from modules.scrapers import PROJECT_ROOT
from modules.scrapers.schema.document_meta import default_sidecar_path

_SOURCE_TO_SITE = {"cvm_ipe": "cvm_ipe", "sabesp_ri": "sabesp_ri"}


def _sha256_file(path: Path) -> str | None:
    if not path.is_file():
        return None
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _read_sidecar_rows(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows


def _sidecar_candidates(
    *,
    campaign_id: str,
    source: str,
    run_id: str,
    sidecar_hint: str | None,
) -> list[Path]:
    site_key = _SOURCE_TO_SITE.get(source, source)
    ordered: list[Path] = []
    if sidecar_hint:
        hint_path = Path(sidecar_hint)
        if not hint_path.is_absolute():
            hint_path = PROJECT_ROOT / hint_path
        ordered.append(hint_path)
    if run_id:
        ordered.append(
            default_sidecar_path(campaign=campaign_id, site_key=site_key, run_id=run_id)
        )
    seen: set[str] = set()
    unique: list[Path] = []
    for path in ordered:
        key = path.as_posix()
        if key not in seen:
            seen.add(key)
            unique.append(path)
    return unique


def load_sidecar_meta_for_record(
    *,
    campaign_id: str,
    source: str,
    run_id: str,
    record_id: str,
    sidecar_hint: str | None = None,
) -> dict[str, Any] | None:
    """Mesma ordem de sidecars usada na fila institucional."""
    for sidecar_path in _sidecar_candidates(
        campaign_id=campaign_id,
        source=source,
        run_id=run_id,
        sidecar_hint=sidecar_hint,
    ):
        for row in _read_sidecar_rows(sidecar_path):
            rid = str(row.get("record_id") or "").strip()
            if rid and rid == record_id:
                enriched = dict(row)
                enriched["_sidecar_path"] = sidecar_path.relative_to(PROJECT_ROOT).as_posix()
                return enriched
    return None


def _normalize_pdf_path(raw: str) -> Path | None:
    text = str(raw or "").strip()
    if not text:
        return None
    path = Path(text)
    if not path.is_absolute():
        path = PROJECT_ROOT / text
    return path


def _stable_id_candidates(record_id: str, stable_id: str | None) -> list[str]:
    out: list[str] = []
    if stable_id:
        out.append(stable_id)
    rid = str(record_id or "").strip()
    if rid.startswith("quarantine_ipe_"):
        out.append(f"ipe_{rid[len('quarantine_ipe_'):]}")
    elif rid.startswith("cvm_ipe_"):
        pass
    dedup: list[str] = []
    seen: set[str] = set()
    for item in out:
        if item and item not in seen:
            seen.add(item)
            dedup.append(item)
    return dedup


def _cache_pdf_by_sha_under_campaign(
    *,
    campaign_id: str,
    source: str,
    expected_sha256: str,
) -> Path | None:
    if source != "cvm_ipe":
        return None
    root = PROJECT_ROOT / "outputs" / "campaigns" / campaign_id / "cache" / "cvm_ipe" / "pdfs"
    if not root.is_dir():
        return None
    target = expected_sha256.lower()
    for pdf in root.glob("*/*.pdf"):
        sha = _sha256_file(pdf)
        if sha and sha.lower() == target:
            return pdf
    return None


def _cache_pdf_by_stable_id(
    *,
    campaign_id: str,
    source: str,
    stable_id: str,
    expected_sha256: str | None,
) -> Path | None:
    if source != "cvm_ipe" or not stable_id:
        return None
    cache_dir = (
        PROJECT_ROOT
        / "outputs"
        / "campaigns"
        / campaign_id
        / "cache"
        / "cvm_ipe"
        / "pdfs"
        / stable_id
    )
    if not cache_dir.is_dir():
        return None
    pdfs = sorted(cache_dir.glob("*.pdf"))
    if not pdfs:
        return None
    if expected_sha256:
        prefix = expected_sha256[:12].lower()
        for pdf in pdfs:
            if pdf.name.lower().startswith(prefix):
                return pdf
        for pdf in pdfs:
            sha = _sha256_file(pdf)
            if sha and sha.lower() == expected_sha256.lower():
                return pdf
    return pdfs[0] if len(pdfs) == 1 else None


@dataclass(frozen=True)
class ResolvedInstitutionalPdf:
    path: Path | None
    resolution_method: str
    sidecar_path: str | None
    meta: dict[str, Any] | None
    historical_bytes_available: bool | None
    current_bytes_available: bool


def resolve_local_pdf_path(
    row: dict[str, Any],
    campaign_id: str,
) -> ResolvedInstitutionalPdf:
    """Sem glob arbitrário (`**/raw/*.pdf` ou curingas amplos)."""
    source = str(row.get("source") or "cvm_ipe")
    record_id = str(row.get("record_id") or "").strip()
    run_id = str(row.get("original_run_id") or row.get("run_id") or "").strip()
    expected_sha = str(row.get("raw_sha256") or "").strip() or None
    hist_avail = row.get("local_bytes_available")
    historical = bool(hist_avail) if hist_avail is not None else None
    hint = str(row.get("quarantine_recoverable_evidence_path") or "").strip() or None

    if not record_id or not run_id:
        return ResolvedInstitutionalPdf(
            path=None,
            resolution_method="missing_record_or_run",
            sidecar_path=None,
            meta=None,
            historical_bytes_available=historical,
            current_bytes_available=False,
        )

    meta = load_sidecar_meta_for_record(
        campaign_id=campaign_id,
        source=source,
        run_id=run_id,
        record_id=record_id,
        sidecar_hint=hint,
    )
    sidecar_rel = str(meta.get("_sidecar_path")) if meta else None

    pdf_path: Path | None = None
    method = "unresolved"
    if meta:
        for key in ("pdf_path", "document_path", "local_pdf"):
            pdf_path = _normalize_pdf_path(str(meta.get(key) or ""))
            if pdf_path and pdf_path.is_file():
                if expected_sha:
                    sha = _sha256_file(pdf_path)
                    if sha and sha.lower() != expected_sha.lower():
                        pdf_path = None
                        continue
                method = f"sidecar_{key}"
                break
            pdf_path = None
        if pdf_path is None and expected_sha:
            cached = _cache_pdf_by_sha_under_campaign(
                campaign_id=campaign_id,
                source=source,
                expected_sha256=expected_sha,
            )
            if cached and cached.is_file():
                pdf_path = cached
                method = "cache_sha256_indexed"
        if pdf_path is None:
            for stable in _stable_id_candidates(
                record_id, str(row.get("stable_id") or meta.get("stable_id") or "").strip() or None
            ):
                cached = _cache_pdf_by_stable_id(
                    campaign_id=campaign_id,
                    source=source,
                    stable_id=stable,
                    expected_sha256=expected_sha,
                )
                if cached and cached.is_file():
                    if expected_sha:
                        sha = _sha256_file(cached)
                        if not sha or sha.lower() != expected_sha.lower():
                            continue
                    pdf_path = cached
                    method = "cache_stable_id_sha_verified"
                    break

    current = bool(pdf_path and pdf_path.is_file())
    return ResolvedInstitutionalPdf(
        path=pdf_path if current else None,
        resolution_method=method,
        sidecar_path=sidecar_rel,
        meta=meta,
        historical_bytes_available=historical,
        current_bytes_available=current,
    )


def verify_expected_byte_sha(path: Path, expected_sha256: str | None) -> dict[str, Any]:
    if not expected_sha256:
        return {"required": False, "verified": None, "observed_sha256": _sha256_file(path)}
    observed = _sha256_file(path)
    return {
        "required": True,
        "verified": bool(observed and observed.lower() == expected_sha256.lower()),
        "observed_sha256": observed,
        "expected_sha256": expected_sha256,
    }