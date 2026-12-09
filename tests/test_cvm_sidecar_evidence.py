"""Resolução estrutural CVM via sidecars."""

from modules.datasets.p8_eligibility import assess_automated_eligibility
from modules.scrapers.benchmark.cvm_sidecar_evidence import structural_status_from_sidecar


def test_structural_complete_from_sidecar_eligible() -> None:
    meta = {
        "raw_sha256": "a" * 64,
        "text_sha256": "b" * 64,
        "extraction": {
            "extraction_status": "complete",
            "raw_sha256": "a" * 64,
            "text_sha256": "b" * 64,
            "page_count": 2,
        },
    }
    assert structural_status_from_sidecar(meta) == "pdf_complete_sidecar"
    decision = assess_automated_eligibility(
        source="cvm_ipe",
        structural="pdf_complete_sidecar",
        link_method="record_id_sidecar_same_run",
        body="corpo",
        document_view="institutional_corporate",
    )
    assert decision.eligible_for_dataset


def test_non_cvm_unknown_body_goes_to_review() -> None:
    decision = assess_automated_eligibility(
        source="exame",
        structural="unknown",
        link_method=None,
        body="texto",
        document_view="journalistic_core",
    )
    assert not decision.eligible_for_dataset
    assert decision.structural_review_reason == "insufficient_structural_evidence"


def test_journalistic_persisted_requires_individual_evidence() -> None:
    decision = assess_automated_eligibility(
        source="exame",
        structural="journalistic_provisional_persisted",
        link_method=None,
        body="texto longo",
        document_view="journalistic_core",
    )
    assert not decision.eligible_for_dataset
    assert decision.structural_review_reason == "insufficient_individual_evidence"


def test_journalistic_window_ok_with_url_link() -> None:
    decision = assess_automated_eligibility(
        source="exame",
        structural="journalistic_window_evidence_ok",
        link_method="url_outcome_eligible",
        body="texto longo",
        document_view="journalistic_core",
    )
    assert decision.eligible_for_dataset