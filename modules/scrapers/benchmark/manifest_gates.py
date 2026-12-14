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


def _metric_num(value: Any) -> float | None:
    if isinstance(value, (int, float)) and value == value and abs(value) != float("inf"):
        return float(value)
    return None


def _evaluate_acceptance_set(key: str, block: dict[str, Any], manifest: dict[str, Any]) -> dict[str, Any]:
    metrics = manifest.get("computed_acceptance_metrics") or {}
    block_metrics = metrics.get(key) or {}
    state = str(block.get("scientific_state") or "")
    if not block.get("frozen"):
        return {"source": key, "state": state or "reserved", "approved": False}

    ref_artifact = block.get("reference_artifact")
    editorial_ref = block.get("editorial_reference_artifact") or ref_artifact
    pert_ref = block.get("pertinence_reference_artifact")
    has_freeze = bool(ref_artifact) and (PROJECT_ROOT / str(ref_artifact)).is_file()
    has_editorial_ref = bool(editorial_ref) and (PROJECT_ROOT / str(editorial_ref)).is_file()

    independence_ok = block.get("independence_proven") is True
    thresholds = manifest.get("metrics") or {}
    ext_th = thresholds.get("extraction") if isinstance(thresholds.get("extraction"), dict) else {}
    pert_th = thresholds.get("pertinence") if isinstance(thresholds.get("pertinence"), dict) else {}

    if block_metrics.get("import_integrity_ok") is False:
        return {
            "source": key,
            "state": "not_evaluable",
            "approved": False,
            "reason": "import_integrity_failed",
        }
    if block_metrics.get("metrics_evaluable") is False:
        return {
            "source": key,
            "state": "not_evaluable",
            "approved": False,
            "reason": "metrics_not_evaluable",
        }
    phase = str(block_metrics.get("review_phase") or "final").lower()
    if phase != "final":
        return {
            "source": key,
            "state": "not_evaluable",
            "approved": False,
            "reason": "provisional_review_phase",
        }
    benchmark_set = str(block_metrics.get("benchmark_set") or "").strip()
    if benchmark_set in {"development", "retrospective_validation"}:
        return {
            "source": key,
            "state": "not_evaluable",
            "approved": False,
            "reason": "wrong_benchmark_set_for_acceptance",
        }
    token_pr = block_metrics.get("editorial_token_pr_status") or block_metrics.get(
        "editorial_token_pr"
    )
    if token_pr == "methodological_pending":
        proxy_only = all(
            _metric_num(block_metrics.get(f"editorial_{m}")) is None
            for m in ("precision", "recall", "f1")
        )
        if proxy_only:
            return {
                "source": key,
                "state": "frozen_pending_evaluation",
                "approved": False,
                "reason": "editorial_token_pr_pending",
            }
    ext_p = _metric_num(block_metrics.get("editorial_precision"))
    ext_r = _metric_num(block_metrics.get("editorial_recall"))
    ext_f1 = _metric_num(block_metrics.get("editorial_f1"))
    pert_p = _metric_num(block_metrics.get("pertinence_precision"))
    pert_r = _metric_num(block_metrics.get("pertinence_recall"))
    pert_f1 = _metric_num(block_metrics.get("pertinence_f1"))
    crit_req = block_metrics.get("critical_cases_requirement_met")
    crit = block_metrics.get("critical_cases_pass_rate")
    crit_threshold = float(thresholds.get("critical_cases_pass_rate", 1.0))
    if crit_req is False:
        crit_ok = False
    elif crit_req is True:
        crit_ok = isinstance(crit, (int, float)) and float(crit) >= crit_threshold
    else:
        crit_ok = isinstance(crit, (int, float)) and float(crit) >= crit_threshold

    if not has_freeze:
        return {
            "source": key,
            "state": "pending_reference",
            "approved": False,
            "reason": "freeze_manifest_missing",
        }
    if not has_editorial_ref and ext_p is None:
        return {
            "source": key,
            "state": "frozen_pending_evaluation",
            "approved": False,
            "reason": "pending_editorial_reference_or_metrics",
        }
    if ext_p is None or ext_r is None or ext_f1 is None:
        return {
            "source": key,
            "state": "frozen_pending_evaluation",
            "approved": False,
            "reason": "extraction_metrics_missing",
        }
    if ext_p < float(ext_th.get("precision_min", 0.95)) or ext_r < float(ext_th.get("recall_min", 0.95)):
        return {"source": key, "state": "evaluated_failed", "approved": False, "reason": "extraction_pr_below"}
    if ext_f1 < float(ext_th.get("f1_min", 0.95)):
        return {"source": key, "state": "evaluated_failed", "approved": False, "reason": "extraction_f1_below"}

    if pert_p is None or pert_r is None or pert_f1 is None:
        return {
            "source": key,
            "state": "frozen_pending_evaluation",
            "approved": False,
            "reason": "pertinence_metrics_missing",
        }
    if pert_p < float(pert_th.get("precision_min", 0.90)) or pert_r < float(pert_th.get("recall_min", 0.90)):
        return {"source": key, "state": "evaluated_failed", "approved": False, "reason": "pertinence_pr_below"}
    if pert_f1 < float(pert_th.get("f1_min", 0.90)):
        return {"source": key, "state": "evaluated_failed", "approved": False, "reason": "pertinence_f1_below"}

    if not crit_ok:
        return {"source": key, "state": "evaluated_failed", "approved": False, "reason": "critical_cases"}

    if not independence_ok:
        return {"source": key, "state": "independence_unverified", "approved": False}

    if pert_ref and not (PROJECT_ROOT / str(pert_ref)).is_file():
        return {"source": key, "state": "pending_reference", "approved": False, "reason": "pertinence_ref_missing"}

    return {"source": key, "state": "scientifically_approved", "approved": True}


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

    frozen_keys = [
        k
        for k, b in (manifest.get("acceptance_sets") or {}).items()
        if isinstance(b, dict) and b.get("frozen")
    ]
    independence_proven_keys = [
        k
        for k, b in (manifest.get("acceptance_sets") or {}).items()
        if isinstance(b, dict) and b.get("frozen") and b.get("independence_proven") is True
    ]
    approved_keys: list[str] = []
    for key, block in (manifest.get("acceptance_sets") or {}).items():
        if not isinstance(block, dict):
            continue
        evaluation = _evaluate_acceptance_set(key, block, manifest)
        per_source.append(evaluation)
        if evaluation.get("approved"):
            approved_keys.append(key)
        if block.get("frozen") and not block.get("reference_artifact"):
            errors.append(f"acceptance_sets.{key}: frozen sem reference_artifact")

    independence_frozen = [
        k for k in frozen_keys if (manifest.get("acceptance_sets") or {}).get(k, {}).get("independence_proven") is True
    ]
    all_frozen_approved = bool(independence_frozen) and all(k in approved_keys for k in independence_frozen)
    if frozen_keys and not independence_proven_keys:
        warnings.append(
            "escopo global: conjuntos congelados sem independência comprovada "
            "(frozen≠independence; ex. CVM)"
        )
    partial_frozen_without_independence = sorted(set(frozen_keys) - set(independence_proven_keys))
    if partial_frozen_without_independence:
        warnings.append(
            "aprovação global não deriva de conjunto congelado parcial: "
            + ", ".join(partial_frozen_without_independence)
        )
        all_frozen_approved = False
    scope_sources = sorted(
        (manifest.get("global_approval_scope") or {}).get("sources")
        or (manifest.get("development_sets") or {}).keys()
    )
    sources_without_approved_acceptance = [s for s in scope_sources if s not in approved_keys]
    if sources_without_approved_acceptance:
        warnings.append(
            "escopo global incompleto: fontes sem aceite aprovado: "
            + ", ".join(sources_without_approved_acceptance)
        )
        all_frozen_approved = False
    global_state = "frozen_pending_evaluation"
    if errors:
        global_state = "evaluated_failed"
    elif all_frozen_approved:
        global_state = "scientifically_approved"
    elif not frozen_keys:
        global_state = "reserved"
        warnings.append("nenhum conjunto congelado")

    return {
        "gate": "scientific_acceptance",
        "ok": not errors,
        "approved": all_frozen_approved and not errors,
        "approved_sources": approved_keys,
        "required_frozen_sources": frozen_keys,
        "global_state": global_state,
        "errors": errors,
        "warnings": warnings,
        "per_source": per_source,
        "pending": global_state in {"frozen_pending_evaluation", "reserved", "independence_unverified"},
        "global_scope": {
            "frozen_acceptance_sets": frozen_keys,
            "independence_proven_sets": independence_proven_keys,
            "frozen_without_independence": sorted(set(frozen_keys) - set(independence_proven_keys)),
            "scope_sources": scope_sources,
            "sources_without_approved_acceptance": sources_without_approved_acceptance,
        },
    }