"""Contratos de tarefas do instrumento de revisão humana."""

from __future__ import annotations

from typing import Any

FAMILY_JUDGMENT_VALUES = frozenset(
    {
        "same_document",
        "mirror",
        "distinct_versions",
        "substantive_difference",
        "incorrect_association",
        "doubt",
    }
)

PARTIAL_CAPTURE_VALUES = frozenset(
    {
        "partial_usable",
        "partial_insufficient",
        "reextract_needed",
        "blocked_missing_source",
    }
)

BENCHMARK_IDENTITY_CONFIRMED_VALUES = frozenset(
    {"sim", "nao", "não", "incerto", "uncertain", "abstain"}
)
BENCHMARK_EDITORIAL_COMPLETE_VALUES = frozenset(
    {"completo", "parcial", "incompleto", "bloqueado", "blocked"}
)
BENCHMARK_PERTINENCE_VALUES = frozenset(
    {"substantiva", "nao_substantiva", "nao substantiva", "ambigua", "ambiguous"}
)

TASK_CONTRACTS: dict[str, dict[str, Any]] = {
    "editorial_standard": {
        "required_fields": ("identity_confirmed", "editorial_complete", "pertinence"),
        "allowed_fields": frozenset(
            {
                "identity_confirmed",
                "editorial_complete",
                "pertinence",
                "access",
                "date_confirmed",
                "issues",
                "notes",
                "reviewer",
            }
        ),
    },
    "cvm_ri_family_pair": {
        "required_fields": ("family_judgment",),
        "allowed_fields": frozenset({"family_judgment", "notes", "reviewer"}),
    },
    "cvm_pdf_partial": {
        "required_fields": ("partial_capture_assessment",),
        "allowed_fields": frozenset(
            {
                "partial_capture_assessment",
                "identity_confirmed",
                "notes",
                "reviewer",
            }
        ),
    },
}

IMMUTABLE_EXPORT_KEYS = frozenset({"id", "protocol", "instrument", "task_kind", "run_id", "text_sha256"})

BINDING_EXACT = frozenset(
    {
        "exact_frozen_hash",
        "exact_authoritative_evidence",
    }
)
BINDING_USABLE = BINDING_EXACT | frozenset({"exact_single_occurrence_unverified"})
BINDING_BLOCKED = frozenset({"missing_capture", "conflicting_binding", "inferred_binding"})


def task_kind_for(task: dict[str, Any]) -> str:
    kind = str(task.get("task_kind") or "").strip()
    if kind:
        return kind
    if task.get("batch") == "lote_4_cvm_pdf_parcial":
        return "cvm_pdf_partial"
    return "editorial_standard"


def completion_state(*, task_kind: str, responses: dict[str, str], bind_state: str) -> str:
    if bind_state in BINDING_BLOCKED:
        return "blocked"
    contract = TASK_CONTRACTS.get(task_kind, TASK_CONTRACTS["editorial_standard"])
    if not any(str(responses.get(k, "")).strip() for k in contract["allowed_fields"]):
        return "not_started"
    for req in contract["required_fields"]:
        val = str(responses.get(req, "")).strip().lower()
        if not val:
            return "draft"
        if req == "family_judgment" and val not in FAMILY_JUDGMENT_VALUES:
            return "invalid"
        if req == "partial_capture_assessment" and val not in PARTIAL_CAPTURE_VALUES:
            return "invalid"
        if req == "identity_confirmed" and val not in BENCHMARK_IDENTITY_CONFIRMED_VALUES:
            return "invalid"
        if req == "editorial_complete" and val not in BENCHMARK_EDITORIAL_COMPLETE_VALUES:
            return "invalid"
        if req == "pertinence" and val not in BENCHMARK_PERTINENCE_VALUES:
            return "invalid"
    return "complete"