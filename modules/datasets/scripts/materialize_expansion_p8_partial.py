"""Materialização candidata parcial P8 (runs institucionais expansão)."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from modules.datasets.document_views import classify_document_view
from modules.scrapers import PROJECT_ROOT
from modules.scrapers.benchmark.cvm_identity import link_csv_row_to_revalidation, load_revalidation_index
from modules.scrapers.benchmark.families import reconcile_cvm_ri_families
from modules.scrapers.schema.csv import normalize_url

_CAMPAIGN = "sabesp_expansao_2026"


def _load_csv(path: Path) -> list[dict[str, str]]:
    try:
        csv.field_size_limit(min(sys.maxsize, 10_000_000))
    except OverflowError:
        csv.field_size_limit(10_000_000)
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def _row_states(row: dict[str, str], *, structural: str) -> dict[str, str]:
    body = (row.get("noticia") or "").strip()
    return {
        "recovery": "persisted_csv",
        "structural_completeness": structural,
        "editorial_completeness": "pending_human",
        "pertinence": "pending",
        "identity": "csv_id",
        "temporal": "csv_date_unverified",
        "exposure": "provisional_collection",
        "scientific_acceptance": "not_approved",
        "eligibility": "candidate_provisional",
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--build-id", default="p8_partial_20261210")
    parser.add_argument(
        "--runs",
        nargs="*",
        default=[
            "wave_b_provisional_cvm_q1_20261209",
            "wave_b_provisional_cvm_q2_20261210",
            "wave_b_ri_identity_revalidated_20261206",
            "wave_b_provisional_ri_q2_20261210",
        ],
    )
    parser.add_argument(
        "--out-dir",
        default="data/campaigns/sabesp_expansao_2026/datasets/candidates/p8_partial_20261210",
    )
    args = parser.parse_args()

    by_stable, by_record = load_revalidation_index(
        PROJECT_ROOT / "docs/research_trail/cvm_pdf_revalidation_20261206.json"
    )
    family_reg = reconcile_cvm_ri_families()
    fam_by_member: dict[str, str] = {}
    for fam in family_reg.get("families") or []:
        fid = str(fam.get("family_id", ""))
        for m in fam.get("members") or []:
            if isinstance(m, dict):
                fam_by_member[m["id"]] = fid

    records: list[dict] = []
    runs_meta: list[dict] = []
    for run_id in args.runs:
        run_root = (
            PROJECT_ROOT / f"data/campaigns/{_CAMPAIGN}/scrapers/runs/{run_id}/raw"
        )
        if not run_root.is_dir():
            runs_meta.append({"run_id": run_id, "error": "missing_run"})
            continue
        for csv_path in sorted(run_root.glob("*.csv")):
            site_key = csv_path.stem
            for row in _load_csv(csv_path):
                rid = row.get("id", "")
                url = row.get("url", "")
                body = (row.get("noticia") or "").strip()
                structural = "unknown"
                if site_key == "cvm_ipe":
                    doc, meth = link_csv_row_to_revalidation(
                        row_id=str(rid),
                        url=str(url),
                        by_record_id=by_record,
                        by_stable=by_stable,
                    )
                    if doc:
                        st = str(doc.get("status", ""))
                        structural = f"pdf_{st}" if st else "pdf_linked"
                    else:
                        structural = "pdf_unlinked"
                text_sha = hashlib.sha256(body.encode()).hexdigest() if body else ""
                view = classify_document_view(
                    fonte=row.get("fonte", site_key),
                    url=url,
                    doc_type_hint=site_key,
                )
                records.append(
                    {
                        "id": rid,
                        "source": site_key,
                        "run_id": run_id,
                        "url": url,
                        "canonical_url": normalize_url(url) if url else "",
                        "csv_data": (row.get("data") or "")[:10],
                        "text_sha256": text_sha,
                        "family_id": fam_by_member.get(str(rid)),
                        "document_view": view.value,
                        "states": _row_states(row, structural=structural),
                    }
                )
            runs_meta.append(
                {
                    "run_id": run_id,
                    "csv": csv_path.relative_to(PROJECT_ROOT).as_posix(),
                    "rows": len(_load_csv(csv_path)),
                }
            )

    text_groups: dict[str, list[str]] = defaultdict(list)
    for rec in records:
        if rec["text_sha256"]:
            text_groups[rec["text_sha256"]].append(rec["id"])

    official_v2 = PROJECT_ROOT / "data/campaigns/sabesp_mestrado/datasets/releases/corpus_official_v2.csv"
    official_ids: set[str] = set()
    official_urls: set[str] = set()
    if official_v2.is_file():
        for row in _load_csv(official_v2):
            official_ids.add(row.get("id", ""))
            if row.get("url"):
                official_urls.add(normalize_url(row["url"]))

    overlap_id = sum(1 for r in records if r["id"] in official_ids)
    overlap_url = sum(
        1 for r in records if r["canonical_url"] and r["canonical_url"] in official_urls
    )

    out_dir = PROJECT_ROOT / args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    inv_path = out_dir / "inventory.jsonl"
    with inv_path.open("w", encoding="utf-8") as handle:
        for rec in records:
            handle.write(json.dumps(rec, ensure_ascii=False) + "\n")

    layers: dict[str, int] = defaultdict(int)
    for rec in records:
        layers[rec["document_view"]] += 1

    manifest = {
        "schema_version": "expansion_p8_partial_v1",
        "build_id": args.build_id,
        "generated_at": datetime.now(ZoneInfo("America/Sao_Paulo")).isoformat(),
        "promote_automatically": False,
        "p8_state": "partial_materialized",
        "input_runs": runs_meta,
        "counts": {
            "physical_records": len(records),
            "distinct_ids": len({r["id"] for r in records}),
            "distinct_text_sha256": len({r["text_sha256"] for r in records if r["text_sha256"]}),
            "text_duplicate_groups": sum(1 for v in text_groups.values() if len(v) > 1),
        },
        "layers": dict(layers),
        "comparison_official_v2": {
            "overlap_id": overlap_id,
            "overlap_url_canonical": overlap_url,
            "new_ids": len(records) - overlap_id,
            "note": "Escopo institucional parcial — não substitui v2 jornalístico",
        },
        "family_registry_sha256": hashlib.sha256(
            json.dumps(family_reg, sort_keys=True).encode()
        ).hexdigest(),
        "inventory_path": inv_path.relative_to(PROJECT_ROOT).as_posix(),
    }
    manifest_path = out_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    print(manifest_path)
    print(json.dumps(manifest["counts"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())