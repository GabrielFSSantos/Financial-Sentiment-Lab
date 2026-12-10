"""Runtime PDF — fixtures nativas sem reportlab obrigatório (B.46)."""

from __future__ import annotations

from modules.datasets.pdf_runtime_validation import (
    _fixture_bytes,
    build_pdf_runtime_validation,
)
from modules.scrapers.core.pdf import extract_pdf_text


def test_native_fixture_without_reportlab_monkeypatch(monkeypatch):
    monkeypatch.setattr(
        "modules.datasets.pdf_runtime_validation._reportlab_native_fixture",
        lambda: None,
    )
    payload = _fixture_bytes("native")
    result = extract_pdf_text(payload, enable_ocr=False)
    assert result.page_count >= 1
    assert result.status.value in {"partial", "ocr_pending", "complete"}


def test_build_validation_exposes_four_fixtures():
    report = build_pdf_runtime_validation(wave="B46", stamp="test")
    probes = report.get("fixture_probes") or {}
    assert set(probes) == {"native", "raster", "mixed", "blank"}
    assert report.get("native_fixture_extract") is not None