"""Auditoria sanitizada de aceitação de build candidato (sem texto integral)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from modules.datasets.corpus_quality import read_csv_dicts
from modules.datasets.matrix_validation import validate_matrix_run
from modules.datasets.official_corpus import resolve_official_corpus_csv
from modules.scrapers import PROJECT_ROOT
from modules.scrapers.config.loader import load_scrapers_configuration
from modules.scrapers.schema.entity_relations import relations_for_record


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _count_jsonl(path: Path) -> int:
    if not path.is_file():
        return 0
    return sum(1 for line in path.read_text(encoding="utf-8").splitlines() if line.strip())


def audit_matrix_recollect() -> dict[str, Any]:
    validation = validate_matrix_run(
        campaign_id="sabesp_scraper_validation",
        run_id="sabesp_validation_20261201",
    )
    run_root = Path(validation["run_root"])
    attempts_path = run_root / "attempts.jsonl"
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
    for csv_path in sorted((run_root / "raw").glob("*.csv")):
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
        "physical_matches_sum_all_attempts": raw_rows == sum_all,
    }


def audit_candidate_build(build_dir: Path) -> dict[str, Any]:
    manifest_path = build_dir / "build_manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"build ausente: {build_dir}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    con_csv = build_dir / "consolidated" / "corpus_candidate_consolidated_v1.csv"
    inc_csv = build_dir / "incremental" / "corpus_incremental_v1.csv"
    con_rows = read_csv_dicts(con_csv)
    inc_rows = read_csv_dicts(inc_csv)
    con_ids = [r.get("id", "") for r in con_rows]
    off_rows = read_csv_dicts(resolve_official_corpus_csv())
    off_ids = {r["id"] for r in off_rows}
    official_in_con = [r["id"] for r in con_rows if r["id"] in off_ids]
    missing_official = [r["id"] for r in off_rows if r["id"] not in set(con_ids)]
    duplicates_path = build_dir / "duplicates_content.jsonl"
    duplicates = _count_jsonl(duplicates_path)
    config = load_scrapers_configuration(project_root=PROJECT_ROOT)
    defaults = config.defaults
    rel_rebuilt = 0
    orphans = 0
    for row in con_rows:
        rel = relations_for_record(row, defaults=defaults)
        if not rel.get("entities"):
            orphans += 1
        rel_rebuilt += 1

    recovery_path = (
        PROJECT_ROOT
        / "outputs/campaigns/sabesp_scraper_validation/directed_recovery/exame_recovery.json"
    )
    recovery_usable = 0
    if recovery_path.is_file():
        rec = json.loads(recovery_path.read_text(encoding="utf-8"))
        recovery_usable = int(rec.get("n_recovered_strict", 0) or 0)

    checks: list[dict[str, Any]] = []
    ok = True

    def check(name: str, passed: bool, detail: str) -> None:
        nonlocal ok
        if not passed:
            ok = False
        checks.append({"check": name, "ok": passed, "detail": detail})

    check(
        "manifest_counts_consolidated",
        manifest.get("n_consolidated") == len(con_rows),
        f"manifest={manifest.get('n_consolidated')} csv={len(con_rows)}",
    )
    check(
        "manifest_counts_incremental",
        manifest.get("n_incremental") == len(inc_rows),
        f"manifest={manifest.get('n_incremental')} csv={len(inc_rows)}",
    )
    check(
        "unique_ids_consolidated",
        len(con_ids) == len(set(con_ids)),
        f"duplicatas={len(con_ids) - len(set(con_ids))}",
    )
    check(
        "csv_jsonl_dataset_alignment",
        len(con_rows) == _count_jsonl(build_dir / "consolidated" / "corpus_candidate_consolidated_v1.jsonl")
        == _count_jsonl(build_dir / "dataset" / "dataset_candidate_v1.jsonl"),
        "consolidated csv/jsonl/dataset alinhados",
    )
    check(
        "official_preservation",
        len(official_in_con) == len(off_ids) - duplicates,
        f"oficial_no_consolidado={len(official_in_con)}/{len(off_ids)} dedupe={duplicates}",
    )
    check(
        "incremental_net_growth",
        len(con_rows) - len(off_ids) + duplicates == len(inc_rows),
        f"crescimento_liquido={len(con_rows) - len(off_ids) + duplicates} incremental={len(inc_rows)}",
    )
    check(
        "revisions_parallel_count",
        manifest.get("n_revisions_parallel") == _count_jsonl(build_dir / "revisions_parallel.jsonl"),
        "revisões paralelas",
    )
    check(
        "exame_recovery_utilizable",
        recovery_usable == 0,
        f"n_recovered_strict={recovery_usable} (esperado 0)",
    )

    hashes = {
        "build_manifest_sha256": _sha256_file(manifest_path),
        "consolidated_csv_sha256": _sha256_file(con_csv),
        "incremental_csv_sha256": _sha256_file(inc_csv),
    }
    for key, rel in (manifest.get("hashes") or {}).items():
        hashes[f"manifest_{key}"] = rel

    return {
        "schema_version": "candidate_acceptance_1",
        "build_id": manifest.get("build_id", build_dir.name),
        "build_dir": str(build_dir),
        "ok": ok,
        "counts": {
            "consolidated": len(con_rows),
            "incremental": len(inc_rows),
            "quarantine_manifest": manifest.get("n_quarantine"),
            "revisions_parallel": manifest.get("n_revisions_parallel"),
            "official_in_consolidated": len(official_in_con),
            "official_missing_ids": missing_official,
            "duplicate_content_skipped": duplicates,
        },
        "entity_relations": {
            "source_run_file_present": False,
            "rebuilt_from_consolidated_rows": rel_rebuilt,
            "rows_without_entity_match": orphans,
            "note": "Relações inferidas offline; menção ≠ relevância (DR-034).",
        },
        "directed_recovery_exame_utilizable": recovery_usable,
        "checks": checks,
        "hashes": hashes,
        "exclusion_counts": manifest.get("exclusion_counts", {}),
    }


def build_acceptance_report(*, build_id: str = "20261202_final_exec") -> dict[str, Any]:
    build_dir = (
        PROJECT_ROOT
        / "data/campaigns/sabesp_scraper_validation/datasets/candidates"
        / build_id
    )
    report = {
        "matrix_recollect": audit_matrix_recollect(),
        "candidate_build": audit_candidate_build(build_dir),
    }
    report["ok"] = report["candidate_build"]["ok"] and report["matrix_recollect"].get(
        "matrix_complete", False
    )
    return report


def write_acceptance_report(out_path: Path, report: dict[str, Any]) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return out_path