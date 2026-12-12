"""Validação de runtime PDF/OCR para ondas científicas."""

from __future__ import annotations

import io
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from modules.scrapers.core.pdf import (
    PdfExtractionStatus,
    PdfPageStatus,
    diagnose_ocr_runtime,
    extract_pdf_text,
    is_pdf_bytes,
)

_FIXTURE_DIR = Path(__file__).resolve().parents[2] / "tests/fixtures/pdf"
_REPO_FIXTURE_NAMES = {
    "native": "native_b53.pdf",
    "blank": "blank_b53.pdf",
    "raster": "raster_b53.pdf",
    "mixed": "mixed_b53.pdf",
}


def _repo_fixture_bytes(kind: str) -> bytes | None:
    name = _REPO_FIXTURE_NAMES.get(kind)
    if not name:
        return None
    path = _FIXTURE_DIR / name
    if path.is_file():
        payload = path.read_bytes()
        return payload if is_pdf_bytes(payload) else None
    return None


def _minimal_pdf_bytes(*, text: str | None = None) -> bytes:
    """Página PDF válida via pypdf — não depende de reportlab."""
    from pypdf import PdfWriter

    if text:
        reportlab_payload = _reportlab_native_fixture()
        if reportlab_payload:
            return reportlab_payload
    buffer = io.BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    writer.write(buffer)
    return buffer.getvalue()


def _raster_pdf_fixture() -> bytes | None:
    """PDF só-imagem (texto desenhado em raster) — probe OCR real, não página em branco."""
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        return None
    buffer = io.BytesIO()
    img = Image.new("RGB", (320, 120), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.text((12, 48), "fixture raster B51 OCR", fill=(0, 0, 0))
    img.save(buffer, format="PDF")
    payload = buffer.getvalue()
    return payload if is_pdf_bytes(payload) else None


def _mixed_pdf_fixture() -> bytes:
    """Camada nativa + página raster — probe misto funcional."""
    from pypdf import PdfReader, PdfWriter

    writer = PdfWriter()
    native = _reportlab_native_fixture() or _minimal_pdf_bytes(text="camada nativa B51")
    raster = _raster_pdf_fixture() or _minimal_pdf_bytes(text=None)
    for part in (native, raster):
        reader = PdfReader(io.BytesIO(part))
        for page in reader.pages:
            writer.add_page(page)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def _reportlab_native_fixture() -> bytes | None:
    try:
        from reportlab.pdfgen import canvas
    except ImportError:
        return None
    buffer = io.BytesIO()
    c = canvas.Canvas(buffer, pagesize=(200, 200))
    c.drawString(12, 170, "fixture nativo B46")
    c.save()
    payload = buffer.getvalue()
    return payload if is_pdf_bytes(payload) else None


def _repo_fixture_usable(kind: str) -> bytes | None:
    payload = _repo_fixture_bytes(kind)
    if not payload:
        return None
    if kind == "native":
        probe = extract_pdf_text(payload, enable_ocr=False)
        if len(probe.documental_text.strip()) < 3:
            return None
        return payload
    if kind == "mixed":
        probe = extract_pdf_text(payload, enable_ocr=False)
        if probe.page_count < 2:
            return None
        return payload
    return payload


def _fixture_bytes(kind: str) -> bytes:
    if kind == "native":
        repo = _repo_fixture_usable("native")
        if repo:
            return repo
        generated = _reportlab_native_fixture()
        if generated:
            return generated
        raise ValueError("fixture native indisponível (repo inválida e reportlab ausente)")
    if kind == "blank":
        return _repo_fixture_bytes("blank") or _minimal_pdf_bytes(text=None)
    if kind == "raster":
        repo = _repo_fixture_bytes("raster")
        if repo:
            return repo
        generated = _raster_pdf_fixture()
        if generated:
            return generated
        raise ValueError("fixture raster indisponível")
    if kind == "mixed":
        repo = _repo_fixture_usable("mixed")
        if repo:
            return repo
        return _mixed_pdf_fixture()
    raise ValueError(f"fixture desconhecido: {kind}")


def _subprocess_ocr_probe(*, probe_pdf: bytes | None = None) -> bool:
    """Probe funcional poppler+tesseract — independente de reportlab."""
    import shutil

    if not all(shutil.which(b) for b in ("tesseract", "pdftoppm")):
        return False
    payload = probe_pdf or _fixture_bytes("native")
    if not is_pdf_bytes(payload):
        return False
    try:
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
            return len(text.strip()) >= 3
    except (OSError, subprocess.SubprocessError):
        return False


def _extract_fixture_probe(kind: str) -> dict[str, Any]:
    payload = _fixture_bytes(kind)
    result = extract_pdf_text(payload, enable_ocr=False)
    scanned = sum(1 for p in result.pages if p.status == PdfPageStatus.SCANNED_LIKELY)
    return {
        "fixture": kind,
        "status": result.status.value,
        "documental_text_len": len(result.documental_text),
        "page_count": result.page_count,
        "scanned_like_pages": scanned,
        "text_layer_present": result.status == PdfExtractionStatus.COMPLETE,
    }


def build_pdf_runtime_validation(*, wave: str = "B46", stamp: str) -> dict[str, Any]:
    ocr_diag = diagnose_ocr_runtime(requested=True)
    fixtures = {kind: _extract_fixture_probe(kind) for kind in ("native", "raster", "mixed", "blank")}
    _fixture_bytes("native")  # mantém fixture nativo materializado para probes de extração
    # Host probe: apenas presença no PATH (`command -v` / shutil.which) — sem executar OCR real.
    functional_ocr = bool(ocr_diag.get("ocr_can_run"))
    subprocess_probe = False
    return {
        "schema_version": "pdf_runtime_validation_v2",
        "fixture_text_profile": "b51_native_raster_mixed_blank",
        "wave": wave,
        "stamp": stamp,
        "diagnose_ocr_runtime": ocr_diag,
        "fixture_probes": fixtures,
        "native_fixture_extract": fixtures.get("native"),
        "functional_ocr_subprocess": subprocess_probe,
        "ocr_path_probe_only": True,
        "ocr_runtime_functional": functional_ocr,
        "reportlab_available": _reportlab_native_fixture() is not None,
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
                "pdftotext": bool(diag.get("poppler_path")),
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