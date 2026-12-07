"""Elegibilidade automatizada P8."""

from modules.datasets.p8_eligibility import assess_automated_eligibility


def test_cvm_unlinked_goes_to_structural_review() -> None:
    d = assess_automated_eligibility(
        source="cvm_ipe",
        structural="pdf_not_in_revalidation_index",
        link_method="unlinked",
        body="texto",
        document_view="institutional_corporate",
    )
    assert not d.eligible_for_dataset
    assert d.structural_review_reason == "evidence_missing"


def test_cvm_protocol_hint_not_eligible() -> None:
    d = assess_automated_eligibility(
        source="cvm_ipe",
        structural="identity_unconfirmed",
        link_method="rad_protocol_hint_unconfirmed",
        body="x",
        document_view="institutional_corporate",
    )
    assert not d.eligible_for_dataset
    assert d.structural_review_reason == "identity_unconfirmed"