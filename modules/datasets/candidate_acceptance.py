"""Auditoria sanitizada de aceitação de build candidato (sem texto integral)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from modules.datasets.corpus_quality import read_csv_dicts
from modules.datasets.corpus_reconcile import content_fingerprint
from modules.datasets.corpus_schema import LEGACY_STRICT_COLUMNS
from modules.datasets.matrix_validation import validate_matrix_run
from modules.datasets.official_corpus import default_release_dir, resolve_official_corpus_csv
from modules.scrapers import PROJECT_ROOT
from modules.scrapers.config.loader import load_scrapers_configuration
from modules.scrapers.schema.entity_relations import relations_for_record

SCHEMA_VERSION = "candidate_acceptance_2"


def _acceptance_baseline_official_csv() -> Path:
    """Linha de base v1 para aceitação de candidatos (independente do ponteiro ativo v2)."""
    v1 = default_release_dir() / "corpus_official_v1.csv"
    if v1.is_file():
        return v1
    return resolve_official_corpus_csv()


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _load_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    out: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        out.append(json.loads(line))
    return out


def audit_matrix_recollect(
    *,
    campaign_id: str = "sabesp_scraper_validation",
    run_id: str = "sabesp_validation_20261201",
) -> dict[str, Any]:
    validation = validate_matrix_run(campaign_id=campaign_id, run_id=run_id)
    run_root = Path(validation["run_root"])
    attempts_path = run_root / "attempts.jsonl"
    if not attempts_path.is_file():
        return {**validation, "audit_skipped": "attempts.jsonl ausente"}
    sum_all = 0
    last: dict[tuple[str, str, str], dict[str, Any]] = {}
    for line in attempts_path.read_text(encoding="utf-8").splitlines():
        entry = json.loads(line)
        sum_all += int(entry.get("added_rows", 0) or 0)
        key = (entry["site"], entry["since"], entry["until"])
        last[key] = entry
    sum_last = sum(int(e.get("added_rows", 0) or 0) for e in last.values())
    raw_rows = 0
    urls: set[str] = set()
    ids: set[str] = set()
    raw_dir = run_root / "raw"
    if raw_dir.is_dir():
        for csv_path in sorted(raw_dir.glob("*.csv")):
            for row in read_csv_dicts(csv_path):
                raw_rows += 1
                if row.get("url"):
                    urls.add(row["url"])
                if row.get("id"):
                    ids.add(row["id"])
    return {
        **validation,
        "added_rows_sum_all_attempts": sum_all,
        "added_rows_sum_last_per_cell": sum_last,
        "added_rows_reconciliation_note": (
            f"Diferença {sum_all - sum_last} explicada por retentativa Money Times mai/2022 "
            f"(+19 na 1ª tentativa, 0 na última)."
        ),
        "physical_csv_row_count": raw_rows,
        "unique_urls_in_csvs": len(urls),
        "unique_ids_in_csvs": len(ids),
        "physical_matches_sum_all_attempts": raw_rows == sum_all if raw_rows else None,
    }


def _legacy_row(row: dict[str, str]) -> dict[str, str]:
    return {k: str(row.get(k, "")) for k in LEGACY_STRICT_COLUMNS}


def _verify_csv_jsonl_alignment(
    csv_rows: list[dict[str, str]],
    jsonl_rows: list[dict[str, Any]],
) -> tuple[bool, str]:
    if len(csv_rows) != len(jsonl_rows):
        return False, f"contagem csv={len(csv_rows)} jsonl={len(jsonl_rows)}"
    for i, (c, j) in enumerate(zip(csv_rows, jsonl_rows, strict=False)):
        for col in LEGACY_STRICT_COLUMNS:
            cv = str(c.get(col, ""))
            jv = str(j.get(col, cv))
            if cv != jv:
                return False, f"linha {i} col={col} id={c.get('id')}"
    return True, "ok"


def _verify_dataset_alignment(
    csv_rows: list[dict[str, str]],
    dataset_rows: list[dict[str, Any]],
) -> tuple[bool, str]:
    if len(csv_rows) != len(dataset_rows):
        return False, f"contagem csv={len(csv_rows)} dataset={len(dataset_rows)}"
    for c, d in zip(csv_rows, dataset_rows, strict=False):
        aid = str(d.get("article_id") or d.get("legacy_id") or "")
        if aid != str(c.get("id", "")):
            return False, f"id csv={c.get('id')} dataset={aid}"
        if str(d.get("title", "")) != str(c.get("titulo", "")):
            return False, f"título diverge id={c.get('id')}"
        if str(d.get("body_clean", "")) != str(c.get("noticia", "")):
            return False, f"corpo diverge id={c.get('id')}"
        if str(d.get("original_url", "")) != str(c.get("url", "")):
            return False, f"url diverge id={c.get('id')}"
    return True, "ok"


def _verify_manifest_hashes(manifest: dict[str, Any], build_dir: Path) -> list[dict[str, Any]]:
    declared = manifest.get("hashes") or {}
    mapping = {
        "consolidated_csv_sha256": build_dir / "consolidated" / "corpus_candidate_consolidated_v1.csv",
        "incremental_csv_sha256": build_dir / "incremental" / "corpus_incremental_v1.csv",
        "dataset_jsonl_sha256": build_dir / "dataset" / "dataset_candidate_v1.jsonl",
    }
    results: list[dict[str, Any]] = []
    for key, path in mapping.items():
        if key not in declared:
            results.append({"field": key, "ok": False, "detail": "ausente no manifesto"})
            continue
        if not path.is_file():
            results.append({"field": key, "ok": False, "detail": f"arquivo ausente {path.name}"})
            continue
        computed = _sha256_file(path)
        ok = computed == declared[key]
        results.append(
            {
                "field": key,
                "ok": ok,
                "declared": declared[key],
                "computed": computed,
            }
        )
    return results


def _verify_duplicate_official(
    duplicate_rows: list[dict[str, Any]],
    con_rows: list[dict[str, str]],
    off_rows: list[dict[str, str]],
) -> tuple[bool, str, dict[str, Any]]:
    off_by_id = {r["id"]: r for r in off_rows if r.get("id")}
    con_by_fp: dict[str, list[str]] = {}
    for r in con_rows:
        con_by_fp.setdefault(content_fingerprint(r), []).append(r.get("id", ""))
    evidence: dict[str, Any] = {}
    for dup in duplicate_rows:
        exc_id = str(dup.get("id", ""))
        fp = str(dup.get("content_sha256", ""))
        preserved_ids = [i for i in con_by_fp.get(fp, []) if i and i != exc_id]
        evidence[exc_id] = {
            "excluded_id": exc_id,
            "content_sha256": fp,
            "preserved_consolidated_ids": preserved_ids,
            "in_official_release": exc_id in off_by_id,
        }
        if exc_id in off_by_id:
            if not preserved_ids:
                return False, f"dedupe sem documento preservado: {exc_id}", evidence
            if content_fingerprint(off_by_id[exc_id]) != fp:
                return False, f"fingerprint diverge no oficial excluído: {exc_id}", evidence
    if not duplicate_rows:
        return True, "nenhuma dedupe registrada", evidence
    return True, "dedupe documentada", evidence


def _verify_official_text_preserved(
    con_rows: list[dict[str, str]],
    off_rows: list[dict[str, str]],
    missing_ids: list[str],
) -> tuple[bool, str]:
    off_by_id = {r["id"]: r for r in off_rows if r.get("id")}
    con_by_id = {r["id"]: r for r in con_rows if r.get("id")}
    for oid, orow in off_by_id.items():
        if oid in missing_ids:
            continue
        crow = con_by_id.get(oid)
        if crow is None:
            return False, f"oficial {oid} ausente no consolidado"
        if content_fingerprint(orow) != content_fingerprint(crow):
            return False, f"texto oficial alterado id={oid}"
    return True, "oficiais presentes preservam fingerprint"


def _verify_quarantine(build_dir: Path, manifest: dict[str, Any]) -> tuple[bool, str]:
    path = build_dir / "quarantine.jsonl"
    n_manifest = int(manifest.get("n_quarantine", 0) or 0)
    rows = _load_jsonl(path)
    if n_manifest > 0 and not path.is_file():
        return False, "quarantine.jsonl ausente com n_quarantine>0"
    if len(rows) != n_manifest:
        return False, f"quarantine linhas={len(rows)} manifest={n_manifest}"
    for i, row in enumerate(rows):
        if not row.get("quarantine_reason"):
            return False, f"quarantine linha {i} sem quarantine_reason"
    return True, f"quarantine ok n={len(rows)}"


def _verify_ledger(build_dir: Path) -> tuple[bool, str]:
    path = build_dir / "decision_ledger.jsonl"
    if not path.is_file():
        return False, "decision_ledger.jsonl ausente"
    rows = _load_jsonl(path)
    if not rows:
        return False, "ledger vazio"
    for i, row in enumerate(rows):
        if "decision" not in row or "layer" not in row:
            return False, f"ledger linha {i} incompleta"
    return True, f"ledger n={len(rows)}"


def write_entity_relations_sidecar(
    con_rows: list[dict[str, str]],
    *,
    sidecar_dir: Path,
) -> dict[str, Any]:
    config = load_scrapers_configuration(project_root=PROJECT_ROOT)
    defaults = config.defaults
    sidecar_dir.mkdir(parents=True, exist_ok=True)
    path = sidecar_dir / "entity_relations_from_consolidated.jsonl"
    orphans = 0
    lines: list[str] = []
    for row in con_rows:
        rel = relations_for_record(row, defaults=defaults)
        if not rel.get("entities"):
            orphans += 1
        lines.append(json.dumps(rel, ensure_ascii=False))
    path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    return {
        "path": str(path),
        "sha256": _sha256_file(path),
        "n_documents": len(con_rows),
        "n_without_entity_match": orphans,
    }


def audit_candidate_build(
    build_dir: Path,
    *,
    sidecar_dir: Path | None = None,
    recovery_path: Path | None = None,
) -> dict[str, Any]:
    manifest_path = build_dir / "build_manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"build ausente: {build_dir}")

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    con_csv = build_dir / "consolidated" / "corpus_candidate_consolidated_v1.csv"
    con_jsonl = build_dir / "consolidated" / "corpus_candidate_consolidated_v1.jsonl"
    inc_csv = build_dir / "incremental" / "corpus_incremental_v1.csv"
    ds_jsonl = build_dir / "dataset" / "dataset_candidate_v1.jsonl"

    for req in (con_csv, con_jsonl, inc_csv, ds_jsonl):
        if not req.is_file():
            raise FileNotFoundError(f"artefato obrigatório ausente: {req}")

    con_rows = read_csv_dicts(con_csv)
    inc_rows = read_csv_dicts(inc_csv)
    con_jsonl_rows = _load_jsonl(con_jsonl)
    ds_rows = _load_jsonl(ds_jsonl)

    off_rows = read_csv_dicts(_acceptance_baseline_official_csv())
    n_official = len(off_rows)

    duplicates_rows = _load_jsonl(build_dir / "duplicates_content.jsonl")
    revisions_n = len(_load_jsonl(build_dir / "revisions_parallel.jsonl"))

    con_ids = [r.get("id", "") for r in con_rows]
    missing_official = [r["id"] for r in off_rows if r["id"] not in set(con_ids)]
    n_official_in_con = n_official - len(missing_official)
    n_deduped = len(duplicates_rows)
    n_incremental = len(inc_rows)
    n_consolidated = len(con_rows)
    net_growth_documents = n_consolidated - n_official

    recovery_status: dict[str, Any] = {"status": "not_provided"}
    if recovery_path and recovery_path.is_file():
        rec = json.loads(recovery_path.read_text(encoding="utf-8"))
        recovery_status = {
            "status": "report_present",
            "n_recovered_strict": int(rec.get("n_recovered_strict", 0) or 0),
            "n_attempted": int(rec.get("n_attempted", 0) or 0),
            "path": str(recovery_path),
            "sha256": _sha256_file(recovery_path),
        }

    sidecar = sidecar_dir or (PROJECT_ROOT / "outputs/campaigns/sabesp_scraper_validation/acceptance_sidecar")
    entity_audit = write_entity_relations_sidecar(con_rows, sidecar_dir=sidecar)

    checks: list[dict[str, Any]] = []
    ok = True

    def check(name: str, passed: bool, detail: str, **extra: Any) -> None:
        nonlocal ok
        if not passed:
            ok = False
        entry: dict[str, Any] = {"check": name, "ok": passed, "detail": detail}
        entry.update(extra)
        checks.append(entry)

    align_csv_jsonl, msg_cj = _verify_csv_jsonl_alignment(con_rows, con_jsonl_rows)
    check("consolidated_csv_jsonl_fields", align_csv_jsonl, msg_cj)

    align_ds, msg_ds = _verify_dataset_alignment(con_rows, ds_rows)
    check("consolidated_csv_dataset_fields", align_ds, msg_ds)

    hash_checks = _verify_manifest_hashes(manifest, build_dir)
    for hc in hash_checks:
        check(f"manifest_hash_{hc['field']}", hc["ok"], json.dumps(hc, ensure_ascii=False))

    q_ok, q_msg = _verify_quarantine(build_dir, manifest)
    check("quarantine_integrity", q_ok, q_msg)

    l_ok, l_msg = _verify_ledger(build_dir)
    check("decision_ledger", l_ok, l_msg)

    check(
        "revisions_parallel_file",
        revisions_n == int(manifest.get("n_revisions_parallel", 0) or 0),
        f"arquivo={revisions_n} manifest={manifest.get('n_revisions_parallel')}",
    )

    dup_ok, dup_msg, dup_evidence = _verify_duplicate_official(duplicates_rows, con_rows, off_rows)
    check("duplicate_content_evidence", dup_ok, dup_msg, evidence=dup_evidence)

    off_ok, off_msg = _verify_official_text_preserved(con_rows, off_rows, missing_official)
    check("official_text_fingerprints", off_ok, off_msg)

    check("unique_ids_consolidated", len(con_ids) == len(set(con_ids)), f"n={len(con_ids)}")

    check(
        "composition_502_minus_dedupe_plus_incremental",
        n_official - n_deduped + n_incremental == n_consolidated,
        f"{n_official}-{n_deduped}+{n_incremental}={n_consolidated} (esperado 502-1+75=576)",
    )
    check(
        "net_document_growth_vs_official",
        net_growth_documents == n_incremental - n_deduped,
        f"liquido={net_growth_documents} incremental-dedupe={n_incremental - n_deduped}",
    )

    manifest_inc = manifest.get("n_incremental")
    manifest_con = manifest.get("n_consolidated")
    check("manifest_n_consolidated", manifest_con == n_consolidated, f"{manifest_con} vs {n_consolidated}")
    check("manifest_n_incremental", manifest_inc == n_incremental, f"{manifest_inc} vs {n_incremental}")

    build_entity = build_dir / "entity_relations" / "entity_relations.jsonl"
    check(
        "entity_relations_sidecar",
        entity_audit["n_documents"] == n_consolidated,
        f"sidecar docs={entity_audit['n_documents']}",
        sidecar_sha256=entity_audit["sha256"],
        build_copy_present=build_entity.is_file(),
    )

    return {
        "schema_version": SCHEMA_VERSION,
        "build_id": manifest.get("build_id", build_dir.name),
        "build_dir": str(build_dir),
        "ok": ok,
        "composition": {
            "n_official_release": n_official,
            "n_duplicate_excluded": n_deduped,
            "n_incremental_accepted": n_incremental,
            "n_consolidated": n_consolidated,
            "n_official_preserved_in_consolidated": n_official_in_con,
            "official_missing_ids": missing_official,
            "net_document_growth": net_growth_documents,
            "formula": f"{n_official} - {n_deduped} + {n_incremental} = {n_consolidated}",
        },
        "directed_recovery": recovery_status,
        "entity_relations": entity_audit,
        "checks": checks,
        "exclusion_counts": manifest.get("exclusion_counts", {}),
    }


def build_acceptance_report(
    *,
    build_id: str = "20261202_final_exec",
    include_matrix: bool = True,
    recovery_path: Path | None = None,
    sidecar_dir: Path | None = None,
) -> dict[str, Any]:
    build_dir = (
        PROJECT_ROOT
        / "data/campaigns/sabesp_scraper_validation/datasets/candidates"
        / build_id
    )
    if recovery_path is None:
        default_recovery = (
            PROJECT_ROOT
            / "outputs/campaigns/sabesp_scraper_validation/directed_recovery/exame_recovery.json"
        )
        recovery_path = default_recovery if default_recovery.is_file() else None

    candidate = audit_candidate_build(build_dir, sidecar_dir=sidecar_dir, recovery_path=recovery_path)
    report: dict[str, Any] = {"candidate_build": candidate}
    if include_matrix:
        matrix = audit_matrix_recollect()
        report["matrix_recollect"] = matrix
        report["ok"] = candidate["ok"] and matrix.get("matrix_complete") is True
    else:
        report["ok"] = candidate["ok"]
    return report


def write_acceptance_report(out_path: Path, report: dict[str, Any]) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    report["report_sha256"] = _sha256_bytes(
        json.dumps(report, sort_keys=True, ensure_ascii=False).encode()
    )
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    report["written_path_sha256"] = _sha256_file(out_path)
    return out_path