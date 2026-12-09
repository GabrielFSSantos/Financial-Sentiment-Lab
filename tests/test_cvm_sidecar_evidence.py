"""Resolução estrutural CVM via sidecars."""

from modules.datasets.p8_eligibility import assess_automated_eligibility
from modules.scrapers.benchmark.cvm_sidecar_evidence import (
    _pdf_page_indices_consistent,
    _regulator_sidecar_evidence_complete,
    structural_status_from_regulator_sidecar,
    structural_status_from_sidecar,
)
from modules.scrapers.core.pdf import PdfExtractResult, PdfExtractionStatus, PdfPageRecord, PdfPageStatus


def test_pdf_to_meta_indices_pass_regulator_validator() -> None:
    pages = [
        PdfPageRecord(
            index=1,
            status=PdfPageStatus.TEXT,
            text_sha256="c" * 64,
            char_count=120,
        ),
        PdfPageRecord(
            index=2,
            status=PdfPageStatus.TEXT,
            text_sha256="d" * 64,
            char_count=90,
        ),
    ]
    extracted = PdfExtractResult(
        documental_text="corpo pdf",
        page_count=2,
        status=PdfExtractionStatus.COMPLETE,
        raw_sha256="a" * 64,
        text_sha256="b" * 64,
        content_type="application/pdf",
        pages=pages,
    )
    meta = {
        "raw_sha256": extracted.raw_sha256,
        "text_sha256": extracted.text_sha256,
        "extraction": extracted.to_meta(),
    }
    assert _pdf_page_indices_consistent(meta["extraction"])
    assert _regulator_sidecar_evidence_complete(meta)
    assert structural_status_from_regulator_sidecar(meta) == "institutional_regulator_document_complete"


def test_pdf_page_index_legacy_and_divergent_fields() -> None:
    legacy_ok = {
        "page_count": 1,
        "pages": [{"page_index": 1}],
    }
    assert _pdf_page_indices_consistent(legacy_ok)
    zero_ok = {"page_count": 2, "pages": [{"index": 0}, {"index": 1}]}
    assert _pdf_page_indices_consistent(zero_ok)
    divergent = {
        "page_count": 1,
        "pages": [{"index": 0, "page_index": 1}],
    }
    assert not _pdf_page_indices_consistent(divergent)


def test_regulator_rejects_malformed_sha256() -> None:
    meta = {
        "raw_sha256": "not-a-hash",
        "text_sha256": "b" * 64,
        "extraction": {"extraction_status": "complete", "content_type": "application/pdf", "page_count": 2},
    }
    assert not _regulator_sidecar_evidence_complete(meta)
    assert structural_status_from_regulator_sidecar(meta) == "institutional_regulator_sidecar_incomplete"


def test_structural_complete_from_sidecar_eligible() -> None:
    meta = {
        "raw_sha256": "a" * 64,
        "text_sha256": "b" * 64,
        "extraction": {
            "extraction_status": "complete",
            "raw_sha256": "a" * 64,
            "text_sha256": "b" * 64,
            "page_count": 2,
            "pages": [{"page_index": 0}, {"page_index": 1}],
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