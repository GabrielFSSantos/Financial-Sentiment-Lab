"""Materialização candidata P8 — inventário, elegíveis, famílias e gate."""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import tempfile
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from modules.datasets.p8_eligibility import assess_automated_eligibility
from modules.datasets.p8_integrity_gate import run_p8_integrity_gate
from modules.datasets.p8_materialize_inputs import _load_csv, load_build_inputs, resolve_all_inputs, sha_file
from modules.datasets.document_views import classify_document_view
from modules.scrapers import PROJECT_ROOT
from modules.scrapers.benchmark.cvm_identity import (
    link_csv_row_to_revalidation,
    load_merged_revalidation_index,
    structural_status_from_revalidation,
)
from modules.scrapers.benchmark.cvm_sidecar_evidence import (
    link_csv_row_to_sidecar,
    load_cvm_sidecar_index,
    structural_status_from_sidecar,
    text_sha256_from_body,
)
from modules.datasets.p8_ri_evidence import link_ri_csv_row, load_ri_sidecar_index, structural_status_from_ri_meta
from modules.scrapers.benchmark.families import reconcile_cvm_ri_families
from modules.scrapers.campaign.target_pertinence import classify_campaign_row

_JOURNALISTIC_PURPOSES = frozenset(
    {
        "journalistic_provisional",
        "journalistic_historical",
        "journalistic_context",
        "journalistic_historical_b6",
    }
)
from modules.scrapers.schema.csv import normalize_url

_CAMPAIGN = "sabesp_expansao_2026"
_DEFAULT_INPUTS = (
    PROJECT_ROOT
    / "configs/campaigns/sabesp_expansao_2026/datasets/p8_build_inputs_b5_20261207.json"
)
_OFFICIAL_V2 = (
    PROJECT_ROOT / "data/campaigns/sabesp_mestrado/datasets/releases/corpus_official_v2.csv"
)
_REVALIDATION = PROJECT_ROOT / "docs/research_trail/cvm_pdf_revalidation_20261206.json"
_COLLECTION = PROJECT_ROOT / "docs/research_trail/cvm_revalidated_collection_20261210.json"


def _pick_text_representative(members: list[dict[str, Any]]) -> str:
    def rank(rec: dict[str, Any]) -> tuple[int, str, str]:
        structural = str(rec.get("structural") or "")
        if "complete" in structural:
            s_rank = 0
        elif "partial" in structural:
            s_rank = 1
        elif "unlinked" in structural or "unknown" in structural:
            s_rank = 3
        else:
            s_rank = 2
        date_key = str(rec.get("csv_data") or "9999-99-99")[:10]
        return (s_rank, date_key, str(rec["id"]))

    return min(members, key=rank)["id"]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--build-id", default="p8_provisional_b5_20261207")
    parser.add_argument(
        "--out-dir",
        default="data/campaigns/sabesp_expansao_2026/datasets/candidates/p8_provisional_b5_20261207",
    )
    parser.add_argument("--inputs-manifest", type=Path, default=_DEFAULT_INPUTS)
    parser.add_argument("--allow-partial-input", action="store_true")
    parser.add_argument("--force", action="store_true", help="Permite sobrescrever diretório de build existente")
    parser.add_argument("--skip-gate", action="store_true")
    args = parser.parse_args()
    if not args.inputs_manifest.is_absolute():
        args.inputs_manifest = (PROJECT_ROOT / args.inputs_manifest).resolve()
    if not Path(args.out_dir).is_absolute():
        args.out_dir = (PROJECT_ROOT / args.out_dir).as_posix()

    out_dir = Path(args.out_dir)
    if out_dir.is_dir() and (out_dir / "manifest.json").is_file() and not args.force:
        print(
            json.dumps(
                {"error": "build_exists", "path": str(out_dir), "hint": "use --force ou novo --out-dir"},
                indent=2,
            )
        )
        return 2

    build_spec = load_build_inputs(args.inputs_manifest)
    input_meta = resolve_all_inputs(build_spec)
    missing_required = [
        e
        for e in input_meta
        if e.get("required")
        and e.get("state") in {"missing_input", "metadata_incomplete", "rejected_input"}
    ]
    if missing_required and not args.allow_partial_input:
        print(json.dumps({"error": "missing_required_inputs", "inputs": missing_required}, indent=2))
        return 2

    by_stable, by_record, index_conflicts = load_merged_revalidation_index(
        _REVALIDATION, _COLLECTION
    )
    cvm_runs = sorted({e["run_id"] for e in input_meta if e["source"] == "cvm_ipe"})
    cvm_sidecar_index = load_cvm_sidecar_index(
        campaign_id=_CAMPAIGN, run_ids=set(cvm_runs)
    )
    ri_runs = sorted({e["run_id"] for e in input_meta if e["source"] == "sabesp_ri"})
    ri_sidecar_index = load_ri_sidecar_index(
        campaign_id=_CAMPAIGN, run_ids=set(ri_runs)
    )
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
    structural_review: list[dict[str, Any]] = []
    pertinence_review: list[dict[str, Any]] = []
    quarantine_ids: set[str] = set()
    review_ids: set[str] = set()
    pertinence_review_ids: set[str] = set()

    eligible_states = {
        "eligible_for_provisional_build",
        "verified_integrity",
        "coverage_partial",
    }

    for spec in input_meta:
        if spec.get("state") == "missing_input":
            ledger.append(
                {"input_key": spec["input_key"], "action": "skip", "reason": spec.get("state")}
            )
            continue
        if not spec.get("required") and spec.get("state") not in eligible_states:
            ledger.append(
                {
                    "input_key": spec["input_key"],
                    "action": "skip",
                    "reason": "optional_input_rejected",
                    "state": spec.get("state"),
                }
            )
            continue
        if spec.get("required") and spec.get("state") not in eligible_states:
            if not args.allow_partial_input:
                ledger.append(
                    {"input_key": spec["input_key"], "action": "skip", "reason": spec.get("state")}
                )
                continue
        csv_path = PROJECT_ROOT / str(spec["csv_path"])
        site_key = str(spec["source"])
        for row in _load_csv(csv_path):
            rid = row.get("id", "")
            url = row.get("url", "")
            body = (row.get("noticia") or "").strip()
            structural = "unknown"
            link_method = ""
            if site_key == "cvm_ipe":
                doc, link_method = link_csv_row_to_revalidation(
                    row_id=str(rid),
                    url=str(url),
                    by_record_id=by_record,
                    by_stable=by_stable,
                )
                structural = structural_status_from_revalidation(doc, link_method=link_method)
                if structural == "pdf_revalidation_unlinked":
                    structural = "pdf_not_in_revalidation_index"
                if structural in {
                    "pdf_not_in_revalidation_index",
                    "identity_unconfirmed",
                } or link_method == "rad_protocol_hint_unconfirmed":
                    body_hash = text_sha256_from_body(body) if body else None
                    smeta, smethod = link_csv_row_to_sidecar(
                        record_id=str(rid),
                        run_id=str(spec["run_id"]),
                        sidecar_index=cvm_sidecar_index,
                        body_text_sha256=body_hash,
                    )
                    if smeta and smethod != "text_sha256_conflict":
                        structural = structural_status_from_sidecar(smeta)
                        link_method = smethod
                    elif smethod == "text_sha256_conflict":
                        structural = "pdf_sidecar_text_hash_conflict"
                        link_method = smethod
            elif not body:
                structural = "empty_body"
            elif str(spec.get("purpose") or "") in _JOURNALISTIC_PURPOSES and spec.get("state") in eligible_states:
                from modules.datasets.p8_journalistic_evidence import (
                    structural_status_for_journalistic_row,
                )

                structural, link_method = structural_status_for_journalistic_row(
                    campaign_id=str(build_spec.get("campaign_id") or "sabesp_expansao_2026"),
                    run_id=str(spec["run_id"]),
                    source=site_key,
                    row_date_raw=str(row.get("data") or ""),
                    body=body,
                    record_id=str(rid),
                    url=url,
                )
            elif site_key == "sabesp_ri" and spec.get("purpose") == "institutional_ri":
                body_hash = text_sha256_from_body(body) if body else None
                rmeta, rmethod = link_ri_csv_row(
                    record_id=str(rid),
                    run_id=str(spec["run_id"]),
                    sidecar_index=ri_sidecar_index,
                    body_text_sha256=body_hash,
                )
                structural = structural_status_from_ri_meta(rmeta)
                link_method = rmethod
                if rmethod == "text_sha256_conflict":
                    structural = "institutional_ri_text_hash_conflict"
            else:
                structural = "unknown"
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
                "link_method": link_method or None,
                "text_storage": f"inline://{text_sha}" if body else None,
                "body": body,
                "states": {
                    "recovery": "persisted_csv",
                    "structural_integrity": "pending",
                    "scientific_acceptance": "not_approved",
                    "exposure": "provisional_collection",
                },
            }
            decision = assess_automated_eligibility(
                source=site_key,
                structural=structural,
                link_method=link_method or None,
                body=body,
                document_view=view.value,
            )
            pert_meta: dict[str, str] | None = None
            if site_key in {
                "infomoney",
                "money_times",
                "exame",
                "g1_economia",
                "valor",
                "midia_ninja",
                "agencia_brasil",
                "agencia_publica",
            }:
                pert_meta = classify_campaign_row(
                    empresa=str(row.get("empresa") or ""),
                    body=body,
                )
                rec["pertinence_disposition"] = pert_meta["pertinence_disposition"]
                rec["pertinence_bucket"] = pert_meta["review_bucket"]
            rec["states"]["structural_integrity"] = decision.structural_state
            rec["states"]["editorial_completeness"] = decision.editorial_state
            if decision.quarantine_reason:
                quarantine.append(
                    {
                        "id": rid,
                        "reason": decision.quarantine_reason,
                        "run_id": spec["run_id"],
                        "source": site_key,
                    }
                )
                quarantine_ids.add(str(rid))
            elif decision.structural_review_reason:
                structural_review.append(
                    {
                        "id": rid,
                        "reason": decision.structural_review_reason,
                        "run_id": spec["run_id"],
                        "source": site_key,
                        "structural": structural,
                        "link_method": link_method or None,
                    }
                )
                review_ids.add(str(rid))
            elif (
                decision.eligible_for_dataset
                and pert_meta
                and pert_meta.get("target_view_eligible") == "false"
            ):
                pertinence_review.append(
                    {
                        "id": rid,
                        "reason": pert_meta.get("pertinence_disposition"),
                        "run_id": spec["run_id"],
                        "source": site_key,
                        "note": pert_meta.get("note"),
                    }
                )
                pertinence_review_ids.add(str(rid))
            records.append(rec)
            ledger.append(
                {
                    "id": rid,
                    "action": "include_inventory",
                    "run_id": spec["run_id"],
                    "source": site_key,
                    "quarantined": str(rid) in quarantine_ids,
                    "structural_review": str(rid) in review_ids,
                    "eligible_automated": decision.eligible_for_dataset
                    and str(rid) not in quarantine_ids
                    and str(rid) not in review_ids
                    and str(rid) not in pertinence_review_ids,
                }
            )

    eligible_records = [
        r
        for r in records
        if str(r["id"]) not in quarantine_ids
        and str(r["id"]) not in review_ids
        and str(r["id"]) not in pertinence_review_ids
    ]

    text_groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for rec in eligible_records:
        if rec["text_sha256"]:
            text_groups[str(rec["text_sha256"])].append(rec)

    representatives: dict[str, str] = {}
    for tsha, group in text_groups.items():
        representatives[tsha] = _pick_text_representative(group)

    dedup_view: list[dict[str, Any]] = []
    for tsha, rep in representatives.items():
        members = [str(r["id"]) for r in text_groups[tsha]]
        dedup_view.append(
            {
                "representative_id": rep,
                "text_sha256": tsha,
                "member_ids": sorted(members),
                "member_count": len(members),
                "dedup_rule": "structural_then_date_then_id_v1",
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
        overlap_id = sum(1 for r in eligible_records if r["id"] in official_ids)
        overlap_url = sum(
            1
            for r in eligible_records
            if r["canonical_url"] and r["canonical_url"] in official_urls
        )
        comparison = {
            "state": "performed",
            "release": _OFFICIAL_V2.relative_to(PROJECT_ROOT).as_posix(),
            "release_sha256": sha_file(_OFFICIAL_V2),
            "overlap_id": overlap_id,
            "overlap_url_canonical": overlap_url,
            "candidate_ids": len({r["id"] for r in eligible_records}),
            "scope_note": "Elegíveis provisórios vs corpus oficial v2 — separar camadas institucional/jornalística",
        }
    else:
        comparison = {
            "state": "comparison_not_performed",
            "reason": "corpus_official_v2.csv ausente",
        }

    layers: dict[str, int] = defaultdict(int)
    for rec in eligible_records:
        layers[str(rec["document_view"])] += 1

    out_dir.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix="p8_staging_", dir=out_dir.parent))

    with (staging / "inventory.jsonl").open("w", encoding="utf-8") as handle:
        for rec in records:
            slim = {k: v for k, v in rec.items() if k != "body"}
            handle.write(json.dumps(slim, ensure_ascii=False) + "\n")

    with (staging / "dataset.jsonl").open("w", encoding="utf-8") as handle:
        for rec in eligible_records:
            handle.write(json.dumps(rec, ensure_ascii=False) + "\n")

    with (staging / "eligible_dataset.jsonl").open("w", encoding="utf-8") as handle:
        for rec in eligible_records:
            handle.write(json.dumps(rec, ensure_ascii=False) + "\n")

    (staging / "deduplicated_view.jsonl").write_text(
        "\n".join(json.dumps(x, ensure_ascii=False) for x in dedup_view) + ("\n" if dedup_view else ""),
        encoding="utf-8",
    )
    (staging / "families.json").write_text(
        json.dumps(family_reg, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    with (staging / "inclusion_ledger.jsonl").open("w", encoding="utf-8") as handle:
        for row in ledger:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    with (staging / "quarantine.jsonl").open("w", encoding="utf-8") as handle:
        for row in quarantine:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    with (staging / "structural_review.jsonl").open("w", encoding="utf-8") as handle:
        for row in structural_review:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    with (staging / "pertinence_review.jsonl").open("w", encoding="utf-8") as handle:
        for row in pertinence_review:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")

    input_manifest_path = staging / "input_runs_manifest.json"
    input_manifest_path.write_text(
        json.dumps(
            {
                "schema_version": "p8_input_runs_v2",
                "build_inputs_ref": args.inputs_manifest.relative_to(PROJECT_ROOT).as_posix(),
                "build_inputs_sha256": sha_file(args.inputs_manifest),
                "entries": input_meta,
            },
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    quality = {
        "schema_version": "p8_quality_v3",
        "inventory_physical_records": len(records),
        "eligible_physical_records": len(eligible_records),
        "structural_review_count": len(structural_review),
        "pertinence_review_count": len(pertinence_review),
        "distinct_ids_inventory": len({r["id"] for r in records}),
        "distinct_ids_eligible": len({r["id"] for r in eligible_records}),
        "distinct_text_sha256_eligible": len(
            {r["text_sha256"] for r in eligible_records if r["text_sha256"]}
        ),
        "text_duplicate_groups_eligible": sum(1 for v in text_groups.values() if len(v) > 1),
        "quarantine_count": len(quarantine),
        "cvm_unlinked_structural": sum(
            1
            for r in records
            if r["source"] == "cvm_ipe"
            and (
                "not_in_revalidation" in str(r["structural"])
                or str(r["structural"]).startswith("pdf_sidecar_unlinked")
            )
        ),
        "cvm_complete_sidecar": sum(
            1 for r in records if r["source"] == "cvm_ipe" and r["structural"] == "pdf_complete_sidecar"
        ),
        "cvm_complete_revalidation": sum(
            1
            for r in records
            if r["source"] == "cvm_ipe" and r["structural"] == "pdf_complete_revalidation"
        ),
        "cvm_index_conflicts": len(index_conflicts),
        "layers_eligible": dict(layers),
        "dataset_semantics": (
            "dataset.jsonl = elegíveis automatizados (exclui quarentena e revisão estrutural)"
        ),
        "global_coverage_ref": "docs/research_trail/global_coverage_matrix_b5_20261207.json",
    }
    (staging / "quality_report.json").write_text(
        json.dumps(quality, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    (staging / "comparison_official_v2.json").write_text(
        json.dumps(comparison, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    manifest = {
        "schema_version": "expansion_p8_v4",
        "build_id": args.build_id,
        "generated_at": datetime.now(ZoneInfo("America/Sao_Paulo")).isoformat(),
        "promote_automatically": False,
        "p8_state": "dataset_materialized",
        "prior_builds": [
            "p8_partial_20261210",
            "p8_provisional_20261211",
            "p8_provisional_b2_20261212",
        ],
        "build_contract": {
            "purpose": build_spec.get("purpose"),
            "require_official_v2_comparison": bool(build_spec.get("require_official_v2_comparison", True)),
        },
        "input_runs": input_meta,
        "counts": {
            "inventory_physical_records": len(records),
            "eligible_physical_records": len(eligible_records),
            "structural_review_count": len(structural_review),
            "pertinence_review_count": len(pertinence_review),
            "physical_records": len(eligible_records),
            "distinct_ids": len({r["id"] for r in eligible_records}),
            "distinct_text_sha256": quality["distinct_text_sha256_eligible"],
            "text_duplicate_groups": quality["text_duplicate_groups_eligible"],
            "deduplicated_representatives": len(dedup_view),
            "quarantine_count": len(quarantine),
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
        "eligible_dataset.jsonl",
        "deduplicated_view.jsonl",
        "families.json",
        "inclusion_ledger.jsonl",
        "quarantine.jsonl",
        "structural_review.jsonl",
        "pertinence_review.jsonl",
        "input_runs_manifest.json",
        "quality_report.json",
        "comparison_official_v2.json",
    ):
        artifact_sha[name] = sha_file(staging / name)
    manifest["artifact_sha256"] = artifact_sha
    (staging / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    if args.skip_gate:
        gate = {"gate": "p8_integrity", "ok": False, "skipped": True, "diagnostic_only": True}
        (staging / "gate_report.json").write_text(
            json.dumps(gate, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        manifest["p8_state"] = "diagnostic_unvalidated"
        manifest["gate"] = gate
        (staging / "manifest.json").write_text(
            json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        print(json.dumps({"diagnostic_staging": str(staging), "gate": gate}, indent=2))
        return 0

    gate = run_p8_integrity_gate(build_dir=staging, manifest=manifest)
    if not gate.get("ok"):
        print(json.dumps({"error": "gate_failed", "staging": str(staging), "gate": gate}, indent=2))
        return 3

    if out_dir.exists():
        raise SystemExit(f"refusing to publish over existing build: {out_dir}")
    shutil.move(str(staging), str(out_dir))
    manifest_path = out_dir / "manifest.json"
    print(manifest_path)
    print(json.dumps({"counts": manifest["counts"], "gate_ok": gate.get("ok")}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())