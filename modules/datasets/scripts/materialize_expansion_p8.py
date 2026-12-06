"""Materialização candidata P8 — inventário, dataset, famílias e gate."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from modules.datasets.p8_integrity_gate import run_p8_integrity_gate
from modules.datasets.document_views import classify_document_view
from modules.scrapers import PROJECT_ROOT
from modules.scrapers.benchmark.cvm_identity import (
    link_csv_row_to_revalidation,
    load_revalidation_index,
    structural_status_from_revalidation,
)
from modules.scrapers.benchmark.families import reconcile_cvm_ri_families
from modules.scrapers.schema.csv import normalize_url

_CAMPAIGN = "sabesp_expansao_2026"
_DEFAULT_RUNS = [
    {"run_id": "wave_b_provisional_cvm_q1_20261209", "source": "cvm_ipe", "required": True},
    {"run_id": "wave_b_provisional_cvm_q2_20261210", "source": "cvm_ipe", "required": True},
    {"run_id": "wave_b_provisional_cvm_2024q3_20261211", "source": "cvm_ipe", "required": True},
    {"run_id": "wave_b_ri_identity_revalidated_20261206", "source": "sabesp_ri", "required": True},
    {"run_id": "wave_b_provisional_ri_q2_20261210", "source": "sabesp_ri", "required": True},
    {"run_id": "wave_b_provisional_ri_2024q3_20261211", "source": "sabesp_ri", "required": True},
]
_OFFICIAL_V2 = (
    PROJECT_ROOT / "data/campaigns/sabesp_mestrado/datasets/releases/corpus_official_v2.csv"
)
_REVALIDATION = PROJECT_ROOT / "docs/research_trail/cvm_pdf_revalidation_20261206.json"


def _load_csv(path: Path) -> list[dict[str, str]]:
    try:
        csv.field_size_limit(min(sys.maxsize, 10_000_000))
    except OverflowError:
        csv.field_size_limit(10_000_000)
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def _sha_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _input_manifest(runs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    meta: list[dict[str, Any]] = []
    for spec in runs:
        run_id = spec["run_id"]
        source = spec["source"]
        run_root = PROJECT_ROOT / f"data/campaigns/{_CAMPAIGN}/scrapers/runs/{run_id}"
        csv_path = run_root / "raw" / f"{source}.csv"
        entry: dict[str, Any] = {
            "campaign_id": _CAMPAIGN,
            "run_id": run_id,
            "source": source,
            "required": spec.get("required", True),
            "csv_path": csv_path.relative_to(PROJECT_ROOT).as_posix() if csv_path.is_file() else None,
            "csv_sha256": _sha_file(csv_path) if csv_path.is_file() else None,
            "run_manifest_exists": (run_root / "run_manifest.json").is_file(),
            "matrix_summary": (
                PROJECT_ROOT / f"outputs/campaigns/{_CAMPAIGN}/scrape/{run_id}/matrix_summary.json"
            ).is_file(),
        }
        if not csv_path.is_file():
            entry["state"] = "missing_run"
        else:
            entry["state"] = "verified"
            entry["row_count"] = len(_load_csv(csv_path))
        meta.append(entry)
    return meta


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--build-id", default="p8_provisional_20261211")
    parser.add_argument(
        "--out-dir",
        default="data/campaigns/sabesp_expansao_2026/datasets/candidates/p8_provisional_20261211",
    )
    parser.add_argument("--allow-partial-input", action="store_true")
    parser.add_argument("--skip-gate", action="store_true")
    args = parser.parse_args()

    runs_spec = _DEFAULT_RUNS
    input_meta = _input_manifest(runs_spec)
    missing_required = [
        e for e in input_meta if e.get("required") and e.get("state") == "missing_run"
    ]
    if missing_required and not args.allow_partial_input:
        print(json.dumps({"error": "missing_required_runs", "runs": missing_required}, indent=2))
        return 2

    by_stable, by_record = load_revalidation_index(_REVALIDATION)
    cvm_runs = [s["run_id"] for s in runs_spec if s["source"] == "cvm_ipe"]
    ri_runs = [s["run_id"] for s in runs_spec if s["source"] == "sabesp_ri"]
    family_reg = reconcile_cvm_ri_families(cvm_runs=cvm_runs, ri_runs=ri_runs)
    fam_by_member: dict[str, str] = {}
    for fam in family_reg.get("families") or []:
        fid = str(fam.get("family_id", ""))
        for m in fam.get("members") or []:
            if isinstance(m, dict) and m.get("id"):
                fam_by_member[str(m["id"])] = fid

    records: list[dict[str, Any]] = []
    ledger: list[dict[str, Any]] = []
    quarantine: list[dict[str, Any]] = []

    for spec in runs_spec:
        entry = next(e for e in input_meta if e["run_id"] == spec["run_id"])
        if entry.get("state") != "verified":
            ledger.append({"run_id": spec["run_id"], "action": "skip", "reason": entry.get("state")})
            continue
        csv_path = PROJECT_ROOT / str(entry["csv_path"])
        site_key = spec["source"]
        for row in _load_csv(csv_path):
            rid = row.get("id", "")
            url = row.get("url", "")
            body = (row.get("noticia") or "").strip()
            structural = "unknown"
            if site_key == "cvm_ipe":
                doc, _meth = link_csv_row_to_revalidation(
                    row_id=str(rid),
                    url=str(url),
                    by_record_id=by_record,
                    by_stable=by_stable,
                )
                structural = structural_status_from_revalidation(doc)
                if structural == "pdf_revalidation_unlinked":
                    structural = "pdf_not_in_revalidation_index"
            elif not body:
                structural = "empty_body"
            text_sha = hashlib.sha256(body.encode()).hexdigest() if body else ""
            view = classify_document_view(
                fonte=row.get("fonte", site_key),
                url=url,
                doc_type_hint=site_key,
            )
            rec = {
                "id": rid,
                "source": site_key,
                "run_id": spec["run_id"],
                "url": url,
                "canonical_url": normalize_url(url) if url else "",
                "csv_data": (row.get("data") or "")[:10],
                "titulo": (row.get("titulo") or "")[:500],
                "text_sha256": text_sha,
                "text_len": len(body),
                "family_id": fam_by_member.get(str(rid)),
                "document_view": view.value,
                "structural": structural,
                "text_storage": f"inline://{text_sha}" if body else None,
                "body": body,
                "states": {
                    "recovery": "persisted_csv",
                    "scientific_acceptance": "not_approved",
                    "exposure": "provisional_collection",
                },
            }
            if structural in {"pdf_partial_revalidation", "empty_body"} or (
                site_key == "cvm_ipe" and "partial" in structural
            ):
                quarantine.append({"id": rid, "reason": structural, "run_id": spec["run_id"]})
            records.append(rec)
            ledger.append({"id": rid, "action": "include", "run_id": spec["run_id"]})

    text_groups: dict[str, list[str]] = defaultdict(list)
    for rec in records:
        if rec["text_sha256"]:
            text_groups[rec["text_sha256"]].append(str(rec["id"]))

    representatives: dict[str, str] = {}
    for tsha, ids in text_groups.items():
        representatives[tsha] = sorted(ids)[0]

    dedup_view: list[dict[str, Any]] = []
    for tsha, rep in representatives.items():
        members = text_groups[tsha]
        dedup_view.append(
            {
                "representative_id": rep,
                "text_sha256": tsha,
                "member_ids": members,
                "member_count": len(members),
            }
        )

    comparison: dict[str, Any]
    if _OFFICIAL_V2.is_file():
        official_ids: set[str] = set()
        official_urls: set[str] = set()
        for row in _load_csv(_OFFICIAL_V2):
            official_ids.add(row.get("id", ""))
            if row.get("url"):
                official_urls.add(normalize_url(row["url"]))
        overlap_id = sum(1 for r in records if r["id"] in official_ids)
        overlap_url = sum(
            1 for r in records if r["canonical_url"] and r["canonical_url"] in official_urls
        )
        comparison = {
            "state": "performed",
            "release": _OFFICIAL_V2.relative_to(PROJECT_ROOT).as_posix(),
            "release_sha256": _sha_file(_OFFICIAL_V2),
            "overlap_id": overlap_id,
            "overlap_url_canonical": overlap_url,
            "candidate_ids": len({r["id"] for r in records}),
            "note": "Escopo institucional candidato vs v2 jornalístico — interpretar separadamente",
        }
    else:
        comparison = {
            "state": "comparison_not_performed",
            "reason": "corpus_official_v2.csv ausente",
        }

    layers: dict[str, int] = defaultdict(int)
    for rec in records:
        layers[str(rec["document_view"])] += 1

    out_dir = PROJECT_ROOT / args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    inv_path = out_dir / "inventory.jsonl"
    with inv_path.open("w", encoding="utf-8") as handle:
        for rec in records:
            slim = {k: v for k, v in rec.items() if k != "body"}
            handle.write(json.dumps(slim, ensure_ascii=False) + "\n")

    ds_path = out_dir / "dataset.jsonl"
    with ds_path.open("w", encoding="utf-8") as handle:
        for rec in records:
            handle.write(json.dumps(rec, ensure_ascii=False) + "\n")

    (out_dir / "deduplicated_view.jsonl").write_text(
        "\n".join(json.dumps(x, ensure_ascii=False) for x in dedup_view) + ("\n" if dedup_view else ""),
        encoding="utf-8",
    )
    (out_dir / "families.json").write_text(
        json.dumps(family_reg, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    with (out_dir / "inclusion_ledger.jsonl").open("w", encoding="utf-8") as handle:
        for row in ledger:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    with (out_dir / "quarantine.jsonl").open("w", encoding="utf-8") as handle:
        for row in quarantine:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")

    input_manifest_path = out_dir / "input_runs_manifest.json"
    input_manifest_path.write_text(
        json.dumps(
            {"schema_version": "p8_input_runs_v1", "runs": input_meta},
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    quality = {
        "schema_version": "p8_quality_v1",
        "physical_records": len(records),
        "distinct_ids": len({r["id"] for r in records}),
        "distinct_text_sha256": len({r["text_sha256"] for r in records if r["text_sha256"]}),
        "text_duplicate_groups": sum(1 for v in text_groups.values() if len(v) > 1),
        "quarantine_count": len(quarantine),
        "cvm_unlinked_structural": sum(
            1 for r in records if r["source"] == "cvm_ipe" and "not_in_revalidation" in str(r["structural"])
        ),
        "layers": dict(layers),
    }
    (out_dir / "quality_report.json").write_text(
        json.dumps(quality, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    (out_dir / "comparison_official_v2.json").write_text(
        json.dumps(comparison, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    manifest = {
        "schema_version": "expansion_p8_v2",
        "build_id": args.build_id,
        "generated_at": datetime.now(ZoneInfo("America/Sao_Paulo")).isoformat(),
        "promote_automatically": False,
        "p8_state": "dataset_materialized",
        "prior_partial_build": "p8_partial_20261210",
        "input_runs": input_meta,
        "counts": {
            "physical_records": len(records),
            "distinct_ids": len({r["id"] for r in records}),
            "distinct_text_sha256": quality["distinct_text_sha256"],
            "text_duplicate_groups": quality["text_duplicate_groups"],
            "deduplicated_representatives": len(dedup_view),
        },
        "layers": dict(layers),
        "comparison_official_v2": comparison,
        "family_registry_sha256": hashlib.sha256(
            json.dumps(family_reg, sort_keys=True).encode()
        ).hexdigest(),
    }

    artifact_sha: dict[str, str] = {}
    for name in (
        "inventory.jsonl",
        "dataset.jsonl",
        "deduplicated_view.jsonl",
        "families.json",
        "inclusion_ledger.jsonl",
        "quarantine.jsonl",
        "input_runs_manifest.json",
        "quality_report.json",
        "comparison_official_v2.json",
    ):
        artifact_sha[name] = _sha_file(out_dir / name)
    manifest["artifact_sha256"] = artifact_sha
    manifest_path = out_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")

    gate = {"skipped": True}
    if not args.skip_gate:
        gate = run_p8_integrity_gate(
            build_dir=out_dir,
            manifest=manifest,
            require_official_v2_comparison=False if comparison["state"] == "comparison_not_performed" else True,
        )
    print(manifest_path)
    print(json.dumps({"counts": manifest["counts"], "gate_ok": gate.get("ok")}, indent=2))
    return 0 if gate.get("ok", True) else 3


if __name__ == "__main__":
    raise SystemExit(main())