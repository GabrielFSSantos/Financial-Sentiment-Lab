"""Elegibilidade automatizada do corpus candidato P8 (não é aprovação científica)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

CVM_SOURCE = "cvm_ipe"
_CVM_STRUCTURAL_OK = frozenset(
    {
        "pdf_complete_revalidation",
        "pdf_complete_sidecar",
    }
)
_JOURNALISTIC_STRUCTURAL_OK = frozenset({"journalistic_window_evidence_ok"})
_JOURNALISTIC_LINK_OK = frozenset({"url_outcome_eligible"})
_RI_STRUCTURAL_OK = frozenset({"institutional_ri_document_complete"})
_RI_LINK_OK = frozenset({"ri_document_meta_same_run"})


@dataclass(frozen=True)
class EligibilityDecision:
    eligible_for_dataset: bool
    structural_state: str
    editorial_state: str
    quarantine_reason: str | None
    structural_review_reason: str | None


def assess_automated_eligibility(
    *,
    source: str,
    structural: str,
    link_method: str | None,
    body: str,
    document_view: str,
) -> EligibilityDecision:
    """Separa quarentena, revisão estrutural e elegíveis provisórios."""
    body = (body or "").strip()
    quarantine: str | None = None
    structural_review: str | None = None

    if not body and source != CVM_SOURCE:
        quarantine = "empty_body"

    if source == CVM_SOURCE:
        if link_method == "rad_protocol_hint_unconfirmed":
            structural_review = "identity_unconfirmed"
        elif structural in {"pdf_partial_revalidation"} or "partial" in structural:
            quarantine = structural
        elif structural in {"pdf_revalidation_unlinked", "pdf_not_in_revalidation_index"}:
            structural_review = "evidence_missing"
        elif structural == "identity_unconfirmed":
            structural_review = structural
        elif structural not in _CVM_STRUCTURAL_OK:
            if structural in {"unknown", "empty_body"}:
                structural_review = "structural_unknown"
            else:
                structural_review = structural

    elif structural in {"empty_body"}:
        quarantine = structural
    elif structural == "journalistic_window_evidence_ok":
        if link_method not in _JOURNALISTIC_LINK_OK:
            structural_review = "insufficient_individual_evidence"
    elif structural == "institutional_ri_document_complete":
        if link_method not in _RI_LINK_OK:
            structural_review = "insufficient_individual_evidence"
    elif structural in {"journalistic_provisional_persisted", "institutional_ri_persisted"}:
        structural_review = "insufficient_individual_evidence"
    elif structural == "unknown":
        if body:
            structural_review = "insufficient_structural_evidence"
        else:
            quarantine = "empty_body"
    else:
        structural_review = "invalid_or_unverified_structural_state"

    if quarantine:
        return EligibilityDecision(
            eligible_for_dataset=False,
            structural_state=structural,
            editorial_state="not_evaluated",
            quarantine_reason=quarantine,
            structural_review_reason=None,
        )

    if structural_review:
        return EligibilityDecision(
            eligible_for_dataset=False,
            structural_state=structural_review,
            editorial_state="not_evaluated",
            quarantine_reason=None,
            structural_review_reason=structural_review,
        )

    editorial = "automated_triage_pending"
    if not body:
        editorial = "not_evaluated"
    return EligibilityDecision(
        eligible_for_dataset=True,
        structural_state=structural if structural != "unknown" else "not_required",
        editorial_state=editorial,
        quarantine_reason=None,
        structural_review_reason=None,
    )