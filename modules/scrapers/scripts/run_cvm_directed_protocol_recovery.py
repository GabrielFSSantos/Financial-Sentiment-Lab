"""Recuperação direcionada de protocolo CVM/IPE (sem nova tentativa cega na fila)."""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from modules.scrapers import PROJECT_ROOT
from modules.scrapers.core.cvm_ipe_catalog import persist_raw_bytes
from modules.scrapers.core.pdf import (
    PdfExtractionStatus,
    PdfPageStatus,
    diagnose_ocr_runtime,
    extract_pdf_text,
    fetch_and_extract_pdf,
)
from modules.scrapers.schema.csv import append_records
from modules.scrapers.cli.matrix_run import pid_alive, _read_lock_meta
from modules.scrapers.schema.document_meta import (
    append_document_meta,
    default_sidecar_path,
    upsert_document_meta,
)

_CAMPAIGN = "sabesp_expansao_2026"
_DEFAULT_URL = (
    "https://www.rad.cvm.gov.br/ENET/frmDownloadDocumento.aspx?"
    "Tela=ext&descTipo=IPE&CodigoInstituicao=1&numProtocolo=984465&numSequencia=509199&numVersao=2"
)
_DEFAULT_STABLE_ID = "ipe_01444324052022020447050828_2"
_DEFAULT_QUARANTINE_ID = f"quarantine_{_DEFAULT_STABLE_ID}"


def _tesseract_available() -> bool:
    return shutil.which("tesseract") is not None


def _ocr_python_deps() -> bool:
    try:
        import pytesseract  # noqa: F401
        from pdf2image import convert_from_bytes  # noqa: F401

        return True
    except ImportError:
        return False


def _load_quarantine_meta(sidecar: Path, quarantine_id: str) -> dict | None:
    if not sidecar.is_file():
        return None
    for line in sidecar.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        if str(row.get("record_id") or "") == quarantine_id:
            return row
    return None


def _directed_eligible(extracted, *, min_chars: int, ocr_blocker: str | None) -> tuple[bool, str]:
    """Somente extração ``complete`` com corpo mínimo é elegível a candidato."""
    scanned = sum(1 for page in extracted.pages if page.status == PdfPageStatus.SCANNED_LIKELY)
    text_len = len(extracted.documental_text or "")
    if extracted.status == PdfExtractionStatus.COMPLETE and text_len >= min_chars and scanned == 0:
        return True, "extraction_complete"
    parts: list[str] = []
    if extracted.status != PdfExtractionStatus.COMPLETE:
        parts.append(f"status={extracted.status.value}")
    if scanned:
        parts.append(f"scanned_pages={scanned}")
    if text_len < min_chars:
        parts.append(f"chars={text_len}")
    if ocr_blocker:
        parts.append(ocr_blocker)
    return False, ";".join(parts) or "not_directed_eligible"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--num-protocolo", default="984465")
    parser.add_argument("--url", default=_DEFAULT_URL)
    parser.add_argument("--stable-id", default=_DEFAULT_STABLE_ID)
    parser.add_argument(
        "--run-id",
        default="wave_cand_full_recollection_b11_cvm_ipe_2022q2_20261207",
    )
    parser.add_argument("--wave", default="B19")
    parser.add_argument("--min-chars", type=int, default=200)
    parser.add_argument("--timeout", type=float, default=60.0)
    parser.add_argument("--use-cache-bytes", type=Path, help="PDF local em vez de refetch RAD")
    parser.add_argument("--skip-network", action="store_true", help="Não refetch; só cache/local")
    parser.add_argument("--enable-ocr", action="store_true", help="Tenta OCR (requer tesseract no host)")
    parser.add_argument("--apply", action="store_true", help="Persiste CSV/sidecar e artefato em research_trail")
    parser.add_argument(
        "--json-out",
        type=Path,
        default=PROJECT_ROOT / "docs/research_trail/cvm_984465_directed_recovery_b19.json",
    )
    parser.add_argument(
        "--revert-b18-partial-directed",
        action="store_true",
        help="Marca reintegração B.18 parcial (984465) como recovery_incomplete no sidecar",
    )
    args = parser.parse_args()

    cache_dir = PROJECT_ROOT / "outputs/campaigns/sabesp_expansao_2026/cache/cvm_ipe"
    sidecar = default_sidecar_path(campaign=_CAMPAIGN, site_key="cvm_ipe", run_id=args.run_id)
    quarantine_id = f"quarantine_{args.stable_id}"
    prior = _load_quarantine_meta(sidecar, quarantine_id)

    ocr_diag = diagnose_ocr_runtime(requested=bool(args.enable_ocr))
    ocr_blocker = ocr_diag.get("blocker")
    enable_ocr = bool(args.enable_ocr and not ocr_blocker)

    run_root = PROJECT_ROOT / f"data/campaigns/{_CAMPAIGN}/scrapers/runs/{args.run_id}"
    lock_path = run_root / ".run.lock"
    lock_meta = _read_lock_meta(lock_path)
    lock_pid = int(lock_meta.get("pid") or 0)
    collector_active = lock_path.is_file() and pid_alive(lock_pid)

    if args.use_cache_bytes:
        raw = Path(args.use_cache_bytes).read_bytes()
        extracted = extract_pdf_text(raw, enable_ocr=enable_ocr)
        refetch_same_as_cache: bool | None = None
    elif args.skip_network:
        cache_pdf = cache_dir / "pdfs" / args.stable_id
        pdfs = sorted(cache_pdf.glob("*.pdf")) if cache_pdf.is_dir() else []
        if len(pdfs) != 1:
            print(
                f"Cache PDF ambíguo para {args.stable_id}: {len(pdfs)} arquivos",
                file=sys.stderr,
            )
            return 2
        raw = pdfs[0].read_bytes()
        extracted = extract_pdf_text(raw, enable_ocr=enable_ocr)
        refetch_same_as_cache = None
    else:
        extracted, raw = fetch_and_extract_pdf(args.url, timeout=args.timeout, enable_ocr=enable_ocr)
        if prior:
            refetch_same_as_cache = str(prior.get("raw_sha256") or "") == extracted.raw_sha256
        else:
            refetch_same_as_cache = None

    stored = persist_raw_bytes(
        cache_dir,
        stable_id=args.stable_id,
        payload=raw,
        source_url=args.url,
    )
    eligible, eligible_reason = _directed_eligible(
        extracted, min_chars=args.min_chars, ocr_blocker=ocr_blocker
    )
    ocr_applied = bool(enable_ocr and extracted.ocr_pages)

    record_id = f"cvm_ipe_{hashlib.sha256(args.stable_id.encode()).hexdigest()[:12]}"

    if args.revert_b18_partial_directed:
        if collector_active:
            print(
                f"Coletor ativo (pid={lock_pid}) — recusa --revert antes de diagnóstico concluído",
                file=sys.stderr,
            )
            return 3
        upsert_document_meta(
            sidecar,
            record_id,
            {
                "directed_recovery": True,
                "directed_wave": "B18",
                "directed_recovery_disposition": "recovery_incomplete",
                "directed_recovery_errata_wave": "B19",
                "directed_recovery_errata_reason": "partial_extraction_not_candidate_eligible",
                "supersedes_quarantine": quarantine_id,
                "protocol": (prior or {}).get("protocol"),
                "url": args.url,
                "stable_id": args.stable_id,
                "extraction": extracted.to_meta(),
                "ocr_blocker": ocr_blocker,
            },
            run_id=args.run_id,
        )
    now_sp = datetime.now(ZoneInfo("America/Sao_Paulo")).isoformat()
    payload: dict = {
        "schema_version": "cvm_directed_protocol_recovery_v1",
        "wave": args.wave,
        "generated_at": now_sp,
        "num_protocolo": args.num_protocolo,
        "stable_id": args.stable_id,
        "quarantine_record_id": quarantine_id,
        "run_id": args.run_id,
        "url": args.url,
        "refetch_same_bytes_as_prior_quarantine": refetch_same_as_cache,
        "prior_quarantine_raw_sha256": (prior or {}).get("raw_sha256"),
        "extraction_status": extracted.status.value,
        "documental_text_len": len(extracted.documental_text or ""),
        "text_sha256": extracted.text_sha256,
        "raw_sha256": extracted.raw_sha256,
        "page_count": extracted.page_count,
        "ocr_pages": list(extracted.ocr_pages),
        "ocr_requested": bool(args.enable_ocr),
        "ocr_applied": ocr_applied,
        "ocr_runtime": ocr_diag,
        "ocr_blocker": ocr_blocker,
        "directed_eligible": eligible,
        "directed_eligible_reason": eligible_reason,
        "page_23": None,
        "reintegrated_record_id": record_id if eligible else None,
        "sidecar_path": sidecar.as_posix(),
        "pdf_path": str(stored.path),
    }
    if extracted.page_count >= 23 and extracted.pages:
        p23 = extracted.pages[22]
        payload["page_23"] = {
            "status": getattr(p23.status, "value", str(p23.status)),
            "char_count": p23.char_count,
            "note": p23.note,
        }

    args.json_out.parent.mkdir(parents=True, exist_ok=True)

    if args.apply and collector_active:
        print(
            f"Coletor ativo (pid={lock_pid}) em {run_root}; recusa persistência --apply",
            file=sys.stderr,
        )
        return 3

    if args.apply and eligible:
            title = "Recuperação direcionada — protocolo 984465"
            if prior:
                proto = str(prior.get("protocol") or "")
                if proto:
                    title = f"Informações Periódicas — {proto}"
            csv_path = (
                PROJECT_ROOT
                / f"data/campaigns/sabesp_expansao_2026/scrapers/runs/{args.run_id}/raw/cvm_ipe.csv"
            )
            delivery = "2022-05-24"
            if prior and prior.get("protocol"):
                delivery = str(prior.get("delivery_date") or delivery)[:10]
            row = {
                "id": record_id,
                "data": delivery,
                "empresa": "Sabesp",
                "setor": "Saneamento",
                "ticker": "SBSP3",
                "titulo": title,
                "noticia": extracted.documental_text,
                "fonte": "CVM/IPE",
                "url": args.url,
            }
            existing = []
            if csv_path.is_file():
                from modules.scrapers.schema.csv import read_csv, write_csv

                existing = [r for r in read_csv(csv_path) if str(r.get("id") or "") != record_id]
                write_csv(csv_path, existing)
            append_records(csv_path, [row])
            meta = {
                "directed_recovery": True,
                "directed_wave": args.wave,
                "directed_recovery_disposition": "candidate_eligible",
                "supersedes_quarantine": quarantine_id,
                "protocol": (prior or {}).get("protocol"),
                "url": args.url,
                "stable_id": args.stable_id,
                "raw_sha256": extracted.raw_sha256,
                "text_sha256": extracted.text_sha256,
                "extraction": extracted.to_meta(),
                "pdf_path": str(stored.path),
                "directed_eligible_reason": eligible_reason,
                "ocr_blocker": ocr_blocker,
            }
            upsert_document_meta(sidecar, record_id, meta, run_id=args.run_id)
            payload["csv_path"] = csv_path.as_posix()

    args.json_out.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    print(json.dumps({k: payload[k] for k in (
        "directed_eligible",
        "directed_eligible_reason",
        "extraction_status",
        "ocr_blocker",
        "refetch_same_bytes_as_prior_quarantine",
        "documental_text_len",
    )}, indent=2))
    return 0 if eligible else 1


if __name__ == "__main__":
    raise SystemExit(main())