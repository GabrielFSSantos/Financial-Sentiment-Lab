"""Construção do inventário individual de benchmark (metadados, sidecars, famílias)."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import re

import yaml

from modules.scrapers import PROJECT_ROOT
from modules.scrapers.benchmark.cvm_identity import (
    link_csv_row_to_revalidation,
    load_revalidation_index,
    structural_status_from_revalidation,
)
from modules.scrapers.benchmark.cvm_sidecar_evidence import (
    link_csv_row_to_sidecar,
    load_site_sidecar_index,
    structural_status_from_sidecar,
    text_sha256_from_body,
)
from modules.scrapers.schema.csv import normalize_url

_CAMPAIGN = "sabesp_expansao_2026"


@dataclass(frozen=True)
class SourceSpec:
    key: str
    run_id: str
    csv_name: str
    sidecar_site_key: str
    benchmark_set: str
    exposure: str
    structural_evidence: Path | None
    editorial_run_ids: tuple[str, ...]
    independence_note: str | None
    merge_all_campaign_runs: bool
    id_allowlist_artifact: Path | None = None


def _allowlist_ids(path: Path | None) -> set[str] | None:
    """IDs de um artefato de congelamento (``documents[].id``); None = sem restrição."""
    if path is None:
        return None
    if not path.is_file():
        return set()
    payload = json.loads(path.read_text(encoding="utf-8"))
    docs = payload.get("documents") if isinstance(payload, dict) else None
    return {str(d.get("id")) for d in (docs or []) if isinstance(d, dict) and d.get("id")}


def load_sources_manifest(path: Path) -> list[SourceSpec]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    specs: list[SourceSpec] = []
    for block, default_set, default_exp in (
        ("development_sources", "development", "scraper_development"),
        ("acceptance_candidate_sources", "acceptance_prospective", "acceptance_prospective"),
    ):
        for item in raw.get(block) or []:
            if not isinstance(item, dict):
                continue
            ev = item.get("structural_evidence")
            allow = item.get("id_allowlist_artifact")
            specs.append(
                SourceSpec(
                    key=str(item["key"]),
                    run_id=str(item["run_id"]),
                    csv_name=str(item["csv"]),
                    sidecar_site_key=str(item.get("sidecar_site_key", item["key"])),
                    benchmark_set=str(item.get("benchmark_set", default_set)),
                    exposure=str(item.get("exposure", default_exp)),
                    structural_evidence=(
                        PROJECT_ROOT / ev if ev else None
                    ),
                    editorial_run_ids=tuple(item.get("editorial_audit_run_ids") or ()),
                    independence_note=item.get("independence_note"),
                    merge_all_campaign_runs=bool(item.get("merge_all_campaign_runs")),
                    id_allowlist_artifact=(PROJECT_ROOT / allow) if allow else None,
                )
            )
    return specs


def _run_recency_key(run_id: str) -> tuple[int, str]:
    m = re.search(r"_(\d{8})(?:_|$)", str(run_id))
    if m:
        return int(m.group(1)), str(run_id)
    return 0, str(run_id)


def _discover_run_ids_with_csv(csv_name: str) -> list[str]:
    root = PROJECT_ROOT / f"data/campaigns/{_CAMPAIGN}/scrapers/runs"
    if not root.is_dir():
        return []
    found: list[str] = []
    for run_dir in root.iterdir():
        if not run_dir.is_dir():
            continue
        if (run_dir / "raw" / csv_name).is_file():
            found.append(run_dir.name)
    return sorted(found, key=_run_recency_key, reverse=True)


def _merge_csv_rows_for_spec(spec: SourceSpec) -> tuple[list[dict[str, str]], dict[str, str], dict[str, Any]]:
    """Retorna linhas, mapa id→run_id de proveniência e metadados agregados do CSV."""
    run_ids: list[str] = [spec.run_id]
    if spec.merge_all_campaign_runs:
        run_ids = _discover_run_ids_with_csv(spec.csv_name)
        if spec.run_id not in run_ids:
            run_ids.insert(0, spec.run_id)
    merged: dict[str, dict[str, str]] = {}
    provenance: dict[str, str] = {}
    per_run_counts: dict[str, int] = {}
    per_run_sha256: dict[str, str | None] = {}
    variants: dict[str, dict[str, str]] = {}
    for run_id in sorted(run_ids, key=_run_recency_key):
        csv_path = _csv_path(run_id, spec.csv_name)
        rows, csv_meta = _load_csv(csv_path)
        if csv_meta.get("error") == "missing":
            continue
        per_run_counts[run_id] = len(rows)
        per_run_sha256[run_id] = csv_meta.get("sha256")
        for row in rows:
            rid = str(row.get("id", ""))
            if not rid:
                continue
            body = (row.get("noticia") or "").strip()
            variants.setdefault(rid, {})[run_id] = text_sha256_from_body(body) if body else ""
            if rid not in merged:
                merged[rid] = dict(row)
                provenance[rid] = run_id
    allow = _allowlist_ids(spec.id_allowlist_artifact)
    allowlist_missing: list[str] = []
    if allow is not None:
        allowlist_missing = sorted(allow - set(merged))
        merged = {rid: row for rid, row in merged.items() if rid in allow}
        provenance = {rid: run for rid, run in provenance.items() if rid in allow}
        variants = {rid: v for rid, v in variants.items() if rid in allow}
    conflicts = [
        {"id": rid, "kept_run_id": provenance.get(rid), "text_sha256_by_run": by_run}
        for rid, by_run in sorted(variants.items())
        if len(set(by_run.values())) > 1
    ]
    csv_meta_agg: dict[str, Any] = {
        "merge_all_campaign_runs": spec.merge_all_campaign_runs,
        "merge_rule": "first_seen_oldest_run_wins",
        "run_ids_considered": run_ids,
        "run_ids_with_csv": sorted(per_run_counts.keys(), key=_run_recency_key, reverse=True),
        "row_count_per_run": per_run_counts,
        "csv_sha256_per_run": per_run_sha256,
        "row_count_merged_unique": len(merged),
        "merge_text_conflicts_count": len(conflicts),
        "merge_text_conflicts_sample": conflicts[:20],
        "primary_run_id": spec.run_id,
    }
    if spec.id_allowlist_artifact is not None:
        csv_meta_agg["id_allowlist_artifact"] = spec.id_allowlist_artifact.relative_to(
            PROJECT_ROOT
        ).as_posix()
        csv_meta_agg["id_allowlist_size"] = len(allow or ())
        csv_meta_agg["id_allowlist_missing_in_csv"] = allowlist_missing
    if not merged and spec.run_id:
        _, primary_meta = _load_csv(_csv_path(spec.run_id, spec.csv_name))
        csv_meta_agg.update({k: primary_meta.get(k) for k in ("path", "exists", "sha256", "error")})
    return list(merged.values()), provenance, csv_meta_agg


def _csv_path(run_id: str, filename: str) -> Path:
    return (
        PROJECT_ROOT
        / f"data/campaigns/{_CAMPAIGN}/scrapers/runs/{run_id}/raw/{filename}"
    )


def _sidecar_path(run_id: str, site_key: str) -> Path:
    return (
        PROJECT_ROOT
        / f"outputs/campaigns/{_CAMPAIGN}/scrape/meta/runs/{run_id}/{site_key}_document_meta.jsonl"
    )


def _load_csv(path: Path) -> tuple[list[dict[str, str]], dict[str, Any]]:
    meta: dict[str, Any] = {
        "path": path.relative_to(PROJECT_ROOT).as_posix(),
        "exists": path.is_file(),
        "sha256": None,
        "row_count": 0,
        "error": None,
    }
    if not path.is_file():
        meta["error"] = "missing"
        return [], meta
    payload = path.read_bytes()
    meta["sha256"] = hashlib.sha256(payload).hexdigest()
    try:
        csv.field_size_limit(min(sys.maxsize, 10_000_000))
    except OverflowError:
        csv.field_size_limit(10_000_000)
    text = payload.decode("utf-8")
    nul_count = text.count("\x00")
    if nul_count:
        # NUL de texto extraído de PDF; o arquivo bruto permanece intacto (sha256 acima).
        meta["nul_bytes_stripped_on_read"] = nul_count
        text = text.replace("\x00", "")
    rows = list(csv.DictReader(io.StringIO(text, newline="")))
    meta["row_count"] = len(rows)
    return rows, meta


def _load_sidecar_index(path: Path) -> dict[str, dict[str, Any]]:
    index: dict[str, dict[str, Any]] = {}
    if not path.is_file():
        return index
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        rid = str(row.get("record_id", ""))
        if rid:
            index[rid] = row
    return index


def _structural_state(
    *,
    source: str,
    row_id: str,
    url: str,
    sidecar: dict[str, Any] | None,
    sidecar_link_method: str | None,
    cvm_by_stable: dict[str, dict[str, Any]],
    cvm_by_record_id: dict[str, dict[str, Any]],
) -> str:
    if source == "cvm_ipe":
        doc, _method = link_csv_row_to_revalidation(
            row_id=row_id,
            url=url,
            by_record_id=cvm_by_record_id,
            by_stable=cvm_by_stable,
        )
        return structural_status_from_revalidation(doc)
    if sidecar and sidecar_link_method and not sidecar_link_method.startswith("unlinked"):
        if sidecar_link_method.endswith("conflict") or "mismatch" in sidecar_link_method:
            return f"sidecar_link_{sidecar_link_method}"
        return structural_status_from_sidecar(sidecar)
    extraction = (sidecar or {}).get("extraction") or {}
    if isinstance(extraction, dict):
        st = str(extraction.get("status") or extraction.get("extraction_status") or "")
        if st:
            return f"sidecar_{st.lower()}"
    return "pending_structural_review"


def _access_state(*, source: str, sidecar: dict[str, Any] | None, text_present: bool) -> str:
    if not text_present:
        return "no_persisted_text"
    if sidecar and sidecar.get("quarantine"):
        return "quarantined_capture"
    if sidecar and (sidecar.get("raw_sha256") or sidecar.get("text_sha256")):
        return "capture_metadata_present"
    if source in {"cvm_ipe", "sabesp_ri"}:
        return "pdf_pipeline_text_persisted"
    return "text_persisted_access_unverified"


def _build_record(
    *,
    spec: SourceSpec,
    row: dict[str, str],
    row_run_id: str,
    sidecar_index: dict[str, list[dict[str, Any]]],
    cvm_by_stable: dict[str, dict[str, Any]],
    cvm_by_record_id: dict[str, dict[str, Any]],
    exame_audit: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    body = (row.get("noticia") or "").strip()
    text_hash = text_sha256_from_body(body) if body else ""
    rid = str(row.get("id", ""))
    sidecar, sidecar_method = link_csv_row_to_sidecar(
        record_id=rid,
        run_id=row_run_id,
        sidecar_index=sidecar_index,
        body_text_sha256=text_hash or None,
    )
    url = (row.get("url") or "").strip()
    structural = _structural_state(
        source=spec.key,
        row_id=rid,
        url=url,
        sidecar=sidecar,
        sidecar_link_method=sidecar_method,
        cvm_by_stable=cvm_by_stable,
        cvm_by_record_id=cvm_by_record_id,
    )
    editorial = exame_audit.get(rid) or {}
    sidecar_capture_run = (
        str((sidecar or {}).get("_sidecar_run_id") or "").strip() or None
    )
    return {
        "id": rid,
        "source": spec.key,
        "url": url,
        "canonical_url": normalize_url(url) if url else "",
        "run_id": row_run_id,
        "historical_run_id": row_run_id,
        "sidecar_capture_run_id": sidecar_capture_run,
        "csv_data": (row.get("data") or "")[:10],
        "titulo": (row.get("titulo") or "")[:200],
        "text_sha256": text_hash,
        "raw_sha256": (sidecar or {}).get("raw_sha256"),
        "body_len": len(body),
        "text_present": bool(body),
        "record_persisted": True,
        "access_state": _access_state(
            source=spec.key, sidecar=sidecar, text_present=bool(body)
        ),
        "structural_extraction": structural,
        "editorial_completeness": editorial.get("triage_status", "pending_human_or_assisted"),
        "pertinence_state": editorial.get("pertinence_triage", "pending"),
        "temporal_precision": "csv_date_unverified",
        "human_review": "required_editorial" if spec.key in {"exame", "midia_ninja", "agencia_publica"} else "structural_only",
        "benchmark_set": spec.benchmark_set,
        "exposure": spec.exposure,
        "independence_note": spec.independence_note,
        "family_id": None,
        "sidecar_linked": sidecar is not None,
        "sidecar_link_method": sidecar_method,
        "editorial_risks": editorial.get("risks") or {},
    }


def build_inventory(
    *,
    sources_path: Path,
    exame_audit_path: Path | None,
    previous_inventory_path: Path | None,
    family_registry_path: Path | None,
) -> dict[str, Any]:
    specs = load_sources_manifest(sources_path)
    now_sp = datetime.now(ZoneInfo("America/Sao_Paulo")).isoformat()
    exame_by_id: dict[str, dict[str, Any]] = {}
    if exame_audit_path and exame_audit_path.is_file():
        audit = json.loads(exame_audit_path.read_text(encoding="utf-8"))
        for rec in audit.get("records") or []:
            exame_by_id[str(rec.get("id", ""))] = {
                "triage_status": rec.get("triage_status"),
                "pertinence_triage": rec.get("pertinence_triage"),
                "risks": rec.get("risks"),
            }

    families_by_member: dict[str, str] = {}
    if family_registry_path and family_registry_path.is_file():
        reg = json.loads(family_registry_path.read_text(encoding="utf-8"))
        for fam in reg.get("families") or []:
            fid = str(fam.get("family_id", ""))
            for mid in fam.get("members") or []:
                if isinstance(mid, dict):
                    families_by_member[str(mid.get("id", ""))] = fid
                else:
                    families_by_member[str(mid)] = fid

    cvm_evidence: Path | None = None
    for spec in specs:
        if spec.structural_evidence and spec.key == "cvm_ipe":
            cvm_evidence = spec.structural_evidence
            break
    cvm_by_stable: dict[str, dict[str, Any]] = {}
    cvm_by_record_id: dict[str, dict[str, Any]] = {}
    if cvm_evidence and cvm_evidence.is_file():
        cvm_by_stable, cvm_by_record_id = load_revalidation_index(cvm_evidence)

    input_reports: list[dict[str, Any]] = []
    development: list[dict[str, Any]] = []
    acceptance: list[dict[str, Any]] = []

    for spec in specs:
        rows, row_provenance, csv_meta = _merge_csv_rows_for_spec(spec)
        run_ids_for_sidecar: set[str] = set(row_provenance.values()) or {spec.run_id}
        if spec.merge_all_campaign_runs:
            run_ids_for_sidecar |= set(_discover_run_ids_with_csv(spec.csv_name))
        sidecar_index = load_site_sidecar_index(
            campaign_id=_CAMPAIGN,
            site_key=spec.sidecar_site_key,
            run_ids=run_ids_for_sidecar,
        )
        sidecar_paths = [
            _sidecar_path(rid, spec.sidecar_site_key)
            for rid in sorted(run_ids_for_sidecar, key=_run_recency_key, reverse=True)
        ]
        sidecar_exists = sum(1 for p in sidecar_paths if p.is_file())
        sidecar_indexed = sum(len(v) for v in sidecar_index.values())
        input_reports.append(
            {
                "source": spec.key,
                "run_id": spec.run_id,
                "csv": csv_meta,
                "sidecar": {
                    "paths_sample": [p.relative_to(PROJECT_ROOT).as_posix() for p in sidecar_paths[:5]],
                    "files_present": sidecar_exists,
                    "records_indexed": sidecar_indexed,
                    "run_ids_indexed": sorted(run_ids_for_sidecar),
                },
            }
        )
        if not rows and csv_meta.get("error") == "missing":
            continue
        if not rows:
            continue
        bucket = development if spec.benchmark_set == "development" else acceptance
        for row in rows:
            rid = str(row.get("id", ""))
            rec = _build_record(
                spec=spec,
                row=row,
                row_run_id=row_provenance.get(rid, spec.run_id),
                sidecar_index=sidecar_index,
                cvm_by_stable=cvm_by_stable,
                cvm_by_record_id=cvm_by_record_id,
                exame_audit=exame_by_id,
            )
            rec["family_id"] = families_by_member.get(rec["id"])
            bucket.append(rec)

    prev_hash = None
    if previous_inventory_path and previous_inventory_path.is_file():
        prev_hash = hashlib.sha256(
            previous_inventory_path.read_bytes()
        ).hexdigest()

    all_recs = development + acceptance
    text_groups: dict[str, list[str]] = {}
    for rec in all_recs:
        th = rec.get("text_sha256") or ""
        if th:
            text_groups.setdefault(th, []).append(rec["id"])

    payload: dict[str, Any] = {
        "schema_version": "benchmark_inventory_individual_v2",
        "generated_at": now_sp,
        "timezone": "America/Sao_Paulo",
        "provenance": {
            "sources_manifest": sources_path.relative_to(PROJECT_ROOT).as_posix(),
            "previous_inventory_sha256": prev_hash,
            "exame_audit": (
                exame_audit_path.relative_to(PROJECT_ROOT).as_posix()
                if exame_audit_path and exame_audit_path.is_file()
                else None
            ),
            "family_registry": (
                family_registry_path.relative_to(PROJECT_ROOT).as_posix()
                if family_registry_path and family_registry_path.is_file()
                else None
            ),
        },
        "input_reports": input_reports,
        "development": development,
        "acceptance_candidates": acceptance,
        "text_hash_duplicate_groups": {
            k: v for k, v in text_groups.items() if len(v) > 1
        },
        "counts": _count_inventory(development, acceptance),
    }
    return payload


def _count_inventory(dev: list[dict], acc: list[dict]) -> dict[str, Any]:
    by_src_dev: dict[str, int] = {}
    for row in dev:
        by_src_dev[row["source"]] = by_src_dev.get(row["source"], 0) + 1
    return {
        "development_total": len(dev),
        "acceptance_candidates": len(acc),
        "development_by_source": by_src_dev,
        "distinct_ids": len({r["id"] for r in dev + acc}),
        "distinct_urls": len({r["url"] for r in dev + acc if r.get("url")}),
        "distinct_text_sha256": len(
            {r["text_sha256"] for r in dev + acc if r.get("text_sha256")}
        ),
        "with_raw_sha256": sum(1 for r in dev + acc if r.get("raw_sha256")),
        "with_family_id": sum(1 for r in dev + acc if r.get("family_id")),
    }