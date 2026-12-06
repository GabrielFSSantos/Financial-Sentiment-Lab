"""Gates de integridade e aceitação científica do benchmark."""

from __future__ import annotations

import json
from typing import Any

import yaml

from modules.scrapers import PROJECT_ROOT


def _recount_inventory(inv: dict[str, Any]) -> dict[str, Any]:
    dev = list(inv.get("development") or [])
    acc = list(inv.get("acceptance_candidates") or [])
    all_recs = dev + acc
    by_src_dev: dict[str, int] = {}
    by_src_acc: dict[str, int] = {}
    for row in dev:
        by_src_dev[row["source"]] = by_src_dev.get(row["source"], 0) + 1
    for row in acc:
        by_src_acc[row["source"]] = by_src_acc.get(row["source"], 0) + 1
    fam_dev = {r.get("family_id") for r in dev if r.get("family_id")}
    fam_acc = {r.get("family_id") for r in acc if r.get("family_id")}
    return {
        "development_total": len(dev),
        "acceptance_candidates": len(acc),
        "development_by_source": by_src_dev,
        "acceptance_by_source": by_src_acc,
        "distinct_ids": len({r["id"] for r in all_recs}),
        "shared_family_ids_dev_acc": sorted(fam_dev & fam_acc),
        "cvm_unlinked": sum(
            1
            for r in dev
            if r.get("source") == "cvm_ipe" and r.get("structural_extraction") == "pdf_revalidation_unlinked"
        ),
    }


def run_integrity_gate(
    *,
    manifest_path: str,
    inventory: dict[str, Any],
) -> dict[str, Any]:
    manifest = yaml.safe_load((PROJECT_ROOT / manifest_path).read_text(encoding="utf-8"))
    recounted = _recount_inventory(inventory)
    declared = inventory.get("counts") or {}
    errors: list[str] = []

    if int(declared.get("development_total") or -1) != recounted["development_total"]:
        errors.append(
            f"counts.development_total stale: declared={declared.get('development_total')} "
            f"recounted={recounted['development_total']}"
        )
    if int(declared.get("acceptance_candidates") or -1) != recounted["acceptance_candidates"]:
        errors.append("counts.acceptance_candidates stale vs recounted records")

    dev_by_declared = declared.get("development_by_source") or {}
    for key, actual in recounted["development_by_source"].items():
        claimed = dev_by_declared.get(key)
        if claimed is not None and int(claimed) != actual:
            errors.append(f"development_sets.{key}: manifest/inventory count {claimed}!={actual}")

    for key, block in (manifest.get("development_sets") or {}).items():
        claimed = int(block.get("n_available") or 0)
        actual = recounted["development_by_source"].get(key)
        if actual is None and claimed > 0:
            errors.append(f"development_sets.{key}: {claimed} declarados mas fonte ausente no inventário")
        elif actual is not None and claimed != actual:
            errors.append(f"development_sets.{key}: manifest={claimed} inventory={actual}")

    for key, block in (manifest.get("acceptance_sets") or {}).items():
        claimed = int(block.get("n_available") or 0)
        inventory_acc = recounted["acceptance_by_source"].get(key, 0)
        freeze_path = block.get("reference_artifact")
        if block.get("frozen") and freeze_path:
            freeze_file = PROJECT_ROOT / str(freeze_path)
            if freeze_file.is_file():
                import json

                frozen = json.loads(freeze_file.read_text(encoding="utf-8"))
                inventory_acc = max(inventory_acc, int(frozen.get("n_selected") or 0))
        if claimed != inventory_acc and not block.get("frozen"):
            errors.append(f"acceptance_sets.{key}: manifest={claimed} inventory={inventory_acc}")
        elif block.get("frozen") and claimed != int(
            (json.loads((PROJECT_ROOT / str(freeze_path)).read_text(encoding="utf-8")).get("n_selected", 0))
            if freeze_path and (PROJECT_ROOT / str(freeze_path)).is_file()
            else 0
        ):
            if freeze_path and (PROJECT_ROOT / str(freeze_path)).is_file():
                import json

                n_frozen = int(
                    json.loads((PROJECT_ROOT / str(freeze_path)).read_text(encoding="utf-8")).get(
                        "n_selected", 0
                    )
                )
                if claimed != n_frozen:
                    errors.append(
                        f"acceptance_sets.{key}: manifest={claimed} frozen={n_frozen}"
                    )

    if recounted["cvm_unlinked"]:
        errors.append(f"cvm_ipe: {recounted['cvm_unlinked']} registros sem vinculação revalidação")

    for rep in inventory.get("input_reports") or []:
        csv_meta = rep.get("csv") or {}
        if csv_meta.get("exists") and int(csv_meta.get("row_count") or 0) == 0:
            errors.append(f"csv vazio: {rep.get('source')} run={rep.get('run_id')}")

    return {
        "gate": "integrity",
        "ok": not errors,
        "errors": errors,
        "recounted": recounted,
    }


def run_scientific_gate(*, manifest: dict[str, Any], inventory: dict[str, Any]) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []
    recounted = _recount_inventory(inventory)

    for key, block in (manifest.get("acceptance_sets") or {}).items():
        if block.get("frozen") and not block.get("reference_artifact"):
            errors.append(f"acceptance_sets.{key}: frozen sem reference_artifact")
        if block.get("frozen") and not block.get("independence_evidence"):
            errors.append(f"acceptance_sets.{key}: frozen sem independence_evidence")
        if block.get("independence_proven") and not block.get("independence_evidence"):
            errors.append(f"acceptance_sets.{key}: independence_proven sem evidência")

    acc = list(inventory.get("acceptance_candidates") or [])
    retrospective = [r for r in acc if r.get("exposure") == "retrospective_validation"]
    exame_block = (manifest.get("acceptance_sets") or {}).get("exame") or {}
    if retrospective and exame_block.get("independence_proven") is True:
        errors.append("exame marcado independence_proven com candidatos retrospective_validation")

    if recounted["shared_family_ids_dev_acc"]:
        warnings.append(
            f"family_id compartilhada dev/acc: {recounted['shared_family_ids_dev_acc']}"
        )

    metrics = manifest.get("metrics") or {}
    for name, block in metrics.items():
        if not isinstance(block, dict):
            continue
        if block.get("precision") is not None and not block.get("reference"):
            warnings.append(f"métrica {name}: precision sem reference declarada")

    frozen_any = any(
        bool((block or {}).get("frozen"))
        for block in (manifest.get("acceptance_sets") or {}).values()
    )
    if not frozen_any:
        warnings.append("nenhum conjunto de aceitação congelado (gate científico pendente)")

    return {
        "gate": "scientific_acceptance",
        "ok": not errors,
        "approved": not errors and frozen_any and not warnings,
        "errors": errors,
        "warnings": warnings,
        "pending": not frozen_any,
    }