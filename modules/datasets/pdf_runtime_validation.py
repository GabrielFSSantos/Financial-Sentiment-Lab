"""Validação de runtime PDF/OCR para ondas científicas."""

from __future__ import annotations

import io
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from modules.scrapers.core.pdf import (
    PdfExtractionStatus,
    diagnose_ocr_runtime,
    extract_pdf_text,
    is_pdf_bytes,
)


def _reportlab_native_fixture() -> bytes | None:
    try:
        from reportlab.pdfgen import canvas
    except ImportError:
        return None
    buffer = io.BytesIO()
    c = canvas.Canvas(buffer, pagesize=(200, 200))
    c.drawString(12, 170, "fixture nativo B45")
    c.save()
    payload = buffer.getvalue()
    return payload if is_pdf_bytes(payload) else None


def _subprocess_ocr_probe() -> bool:
    """Probe funcional poppler+tesseract quando binários existem."""
    import shutil

    if not all(shutil.which(b) for b in ("tesseract", "pdftoppm")):
        return False
    try:
        payload = _reportlab_native_fixture()
        if not payload:
            return False
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            mini = tdir / "probe.pdf"
            mini.write_bytes(payload)
            prefix = tdir / "page"
            subprocess.run(
                ["pdftoppm", "-png", "-f", "1", "-l", "1", str(mini), str(prefix)],
                check=True,
                capture_output=True,
                timeout=45,
            )
            png = next(tdir.glob("page*.png"), None)
            if not png:
                return False
            subprocess.run(
                ["tesseract", str(png), str(tdir / "out"), "-l", "por+eng"],
                check=True,
                capture_output=True,
                timeout=45,
            )
            text = (tdir / "out.txt").read_text(encoding="utf-8", errors="replace")
            return "fixture" in text.lower() or "nativo" in text.lower()
    except (OSError, subprocess.SubprocessError):
        return False


def build_pdf_runtime_validation(*, wave: str = "B45", stamp: str) -> dict[str, Any]:
    ocr_diag = diagnose_ocr_runtime(requested=True)
    native_payload = _reportlab_native_fixture()
    native_extract: dict[str, Any] | None = None
    if native_payload:
        result = extract_pdf_text(native_payload, enable_ocr=False)
        native_extract = {
            "status": result.status.value,
            "documental_text_len": len(result.documental_text),
            "page_count": result.page_count,
            "text_layer_present": result.status == PdfExtractionStatus.COMPLETE,
        }
    functional_ocr = bool(ocr_diag.get("ocr_can_run")) and _subprocess_ocr_probe()
    return {
        "schema_version": "pdf_runtime_validation_v1",
        "wave": wave,
        "stamp": stamp,
        "diagnose_ocr_runtime": ocr_diag,
        "native_fixture_extract": native_extract,
        "functional_ocr_subprocess": functional_ocr,
        "ocr_runtime_functional": functional_ocr,
        "poppler_available": bool(ocr_diag.get("poppler_path")),
        "tesseract_available": bool(ocr_diag.get("tesseract_path")),
    }


def merged_ocr_probe_for_recovery(validation: dict[str, Any] | None = None) -> dict[str, Any]:
    """Formato legado consumido por `institutional_recovery_*`."""
    if validation:
        diag = validation.get("diagnose_ocr_runtime") or {}
        functional = bool(validation.get("ocr_runtime_functional"))
        return {
            "binaries_present": {
                "tesseract": bool(diag.get("tesseract_path")),
                "pdftoppm": bool(diag.get("poppler_path")),
                "pdftotext": None,
                "pdfinfo": None,
            },
            "tesseract_version_ok": bool(diag.get("tesseract_path")),
            "languages": ["por"] if diag.get("por_lang_available") else [],
            "functional_ocr": functional,
            "ocr_runtime_functional": functional,
            "blocker": diag.get("blocker"),
        }
    built = build_pdf_runtime_validation(wave="probe", stamp="inline")
    diag = built.get("diagnose_ocr_runtime") or {}
    functional = bool(built.get("ocr_runtime_functional"))
    return {
        "binaries_present": {
            "tesseract": bool(diag.get("tesseract_path")),
            "pdftoppm": bool(diag.get("poppler_path")),
        },
        "tesseract_version_ok": bool(diag.get("tesseract_path")),
        "languages": ["por"] if diag.get("por_lang_available") else [],
        "functional_ocr": functional,
        "ocr_runtime_functional": functional,
        "blocker": diag.get("blocker"),
    }