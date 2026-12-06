"""Gates de integridade e aceitação científica do benchmark."""

from __future__ import annotations

import json
from typing import Any

import yaml

from modules.scrapers import PROJECT_ROOT

SCIENTIFIC_STATES = frozenset(
    {
        "invalid_integrity",
        "reserved",
        "frozen_pending_evaluation",
        "independence_unverified",
        "pending_reference",
        "not_evaluable",
        "evaluated_failed",
        "evaluated_passed",
        "scientifically_approved",
    }
)


def _recount_inventory(inv: dict[str, Any]) -> dict[str, Any]:
    dev = list(inv.get("development") or [])
    acc = list(inv.get("acceptance_candidates") or [])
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
        "shared_family_ids_dev_acc": sorted(fam_dev & fam_acc),
        "cvm_unlinked": sum(
            1
            for r in dev
            if r.get("source") == "cvm_ipe"
            and r.get("structural_extraction") == "pdf_revalidation_unlinked"
        ),
    }


def _freeze_document_count(freeze_path: str | None) -> int | None:
    if not freeze_path:
        return None
    path = PROJECT_ROOT / freeze_path
    if not path.is_file():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    docs = data.get("documents")
    if isinstance(docs, list):
        return len(docs)
    n = data.get("n_selected")
    return int(n) if n is not None else None


def run_integrity_gate(
    *,
    manifest_path: str,
    inventory: dict[str, Any],
) -> dict[str, Any]:
    manifest = yaml.safe_load((PROJECT_ROOT / manifest_path).read_text(encoding="utf-8"))
    recounted = _recount_inventory(inventory)
    declared = inventory.get("counts") or {}
    errors: list[str] = []

    dev_declared = declared.get("development_total")
    if dev_declared is not None and int(dev_declared) != recounted["development_total"]:
        errors.append(
            f"counts.development_total stale: declared={dev_declared} recounted={recounted['development_total']}"
        )
    acc_declared = declared.get("acceptance_candidates")
    if acc_declared is not None and int(acc_declared) != recounted["acceptance_candidates"]:
        errors.append("counts.acceptance_candidates stale vs recounted")

    dev_by_declared = declared.get("development_by_source") or {}
    for key, actual in recounted["development_by_source"].items():
        if key in dev_by_declared and int(dev_by_declared[key]) != actual:
            errors.append(f"development_sets.{key}: inventory count {actual}!={dev_by_declared[key]}")

    for key, block in (manifest.get("development_sets") or {}).items():
        if not isinstance(block, dict):
            continue
        if "n_available" not in block:
            continue
        claimed = int(block["n_available"])
        actual = recounted["development_by_source"].get(key)
        if actual is None and claimed > 0:
            errors.append(f"development_sets.{key}: {claimed} declarados mas fonte ausente no inventário")
        elif actual is not None and claimed != actual:
            errors.append(f"development_sets.{key}: manifest={claimed} inventory={actual}")

    for key, block in (manifest.get("acceptance_sets") or {}).items():
        if not isinstance(block, dict):
            continue
        if "n_available" not in block:
            continue
        claimed = int(block["n_available"])
        if block.get("frozen") and block.get("reference_artifact"):
            freeze_file = PROJECT_ROOT / str(block["reference_artifact"])
            if not freeze_file.is_file():
                errors.append(f"acceptance_sets.{key}: frozen mas arquivo ausente")
                continue
            n_docs = _freeze_document_count(str(block["reference_artifact"]))
            if n_docs is None or claimed != n_docs:
                errors.append(
                    f"acceptance_sets.{key}: manifest={claimed} freeze_docs={n_docs}"
                )
            continue
        actual = recounted["acceptance_by_source"].get(key, 0)
        if claimed != actual:
            errors.append(f"acceptance_sets.{key}: manifest={claimed} inventory={actual}")

    if recounted["cvm_unlinked"]:
        errors.append(f"cvm_ipe: {recounted['cvm_unlinked']} sem vinculação revalidação")

    prot = manifest.get("scientific_protection_manifest")
    if prot:
        prot_path = PROJECT_ROOT / str(prot)
        if not prot_path.is_file():
            errors.append(f"scientific_protection_manifest ausente: {prot}")

    return {
        "gate": "integrity",
        "ok": not errors,
        "state": "invalid_integrity" if errors else "integrity_ok",
        "errors": errors,
        "recounted": recounted,
    }


def _evaluate_acceptance_set(key: str, block: dict[str, Any], manifest: dict[str, Any]) -> dict[str, Any]:
    metrics = manifest.get("computed_acceptance_metrics") or {}
    block_metrics = metrics.get(key) or {}
    state = str(block.get("scientific_state") or "")
    if not block.get("frozen"):
        return {"source": key, "state": state or "reserved", "approved": False}
    if block.get("independence_proven") is True:
        independence_ok = True
    elif block.get("independence_evidence"):
        independence_ok = False
    else:
        independence_ok = False
    has_reference = bool(block.get("reference_artifact"))
    precision = block_metrics.get("editorial_precision")
    recall = block_metrics.get("editorial_recall")
    thresholds = manifest.get("metrics") or {}
    ext_ok = False
    pert_ok = False
    if isinstance(precision, (int, float)) and isinstance(recall, (int, float)):
        ext_thresh = (thresholds.get("extraction") or {}) if isinstance(thresholds.get("extraction"), dict) else {}
        if precision >= float(ext_thresh.get("precision_min", 0.95)) and recall >= float(
            ext_thresh.get("recall_min", 0.95)
        ):
            ext_ok = True
    pending_ref = not has_reference or precision is None
    if pending_ref:
        return {
            "source": key,
            "state": "frozen_pending_evaluation",
            "approved": False,
            "reason": "pending_reference_or_metrics",
        }
    if not independence_ok:
        return {
            "source": key,
            "state": "independence_unverified",
            "approved": False,
        }
    if not ext_ok:
        return {"source": key, "state": "evaluated_failed", "approved": False}
    return {"source": key, "state": "evaluated_passed", "approved": True}


def run_scientific_gate(
    *,
    manifest: dict[str, Any],
    inventory: dict[str, Any],
    integrity_ok: bool,
) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []
    per_source: list[dict[str, Any]] = []

    if not integrity_ok:
        return {
            "gate": "scientific_acceptance",
            "ok": False,
            "approved": False,
            "global_state": "invalid_integrity",
            "errors": ["integridade não aprovada"],
            "warnings": [],
            "per_source": [],
            "pending": True,
        }

    recounted = _recount_inventory(inventory)
    if recounted["shared_family_ids_dev_acc"]:
        errors.append(
            f"família compartilhada dev/acc: {recounted['shared_family_ids_dev_acc']}"
        )

    retrospective = [
        r
        for r in (inventory.get("acceptance_candidates") or [])
        if r.get("exposure") == "retrospective_validation"
    ]
    exame_block = (manifest.get("acceptance_sets") or {}).get("exame") or {}
    if retrospective and exame_block.get("independence_proven") is True:
        errors.append("exame independence_proven com candidatos retrospective_validation")

    any_approved = False
    for key, block in (manifest.get("acceptance_sets") or {}).items():
        if not isinstance(block, dict):
            continue
        evaluation = _evaluate_acceptance_set(key, block, manifest)
        per_source.append(evaluation)
        if evaluation.get("approved"):
            any_approved = True
        if block.get("frozen") and not block.get("reference_artifact"):
            errors.append(f"acceptance_sets.{key}: frozen sem reference_artifact")

    global_state = "frozen_pending_evaluation"
    if errors:
        global_state = "evaluated_failed"
    elif any_approved:
        global_state = "scientifically_approved"
    elif not any((b or {}).get("frozen") for b in (manifest.get("acceptance_sets") or {}).values()):
        global_state = "reserved"
        warnings.append("nenhum conjunto congelado")

    return {
        "gate": "scientific_acceptance",
        "ok": not errors,
        "approved": any_approved and not errors,
        "global_state": global_state,
        "errors": errors,
        "warnings": warnings,
        "per_source": per_source,
        "pending": global_state in {"frozen_pending_evaluation", "reserved", "independence_unverified"},
    }