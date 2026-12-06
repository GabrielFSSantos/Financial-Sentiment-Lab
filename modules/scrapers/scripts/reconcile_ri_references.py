"""Reconcilia referências RI (identidade, PDF, pertinência)."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from modules.scrapers import PROJECT_ROOT
from modules.scrapers.core.cvm_ipe_catalog import persist_raw_bytes
from modules.scrapers.core.mziq_ri import (
    MziqQueryError,
    fetch_documents_for_year,
    list_category_years,
    parse_mziq_download_url,
)
from modules.scrapers.core.pdf import PdfExtractionStatus, fetch_and_extract_pdf


def _legacy_file_id(url: str) -> str:
    parts = [segment for segment in url.split("/") if segment]
    for token in reversed(parts):
        if len(token) >= 8 and "?" not in token:
            return token.split("?")[0]
    return ""


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--since", default="2024-01-01")
    parser.add_argument("--until", default="2024-03-31")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()

    from datetime import date

    from modules.scrapers.config.loader import load_scrapers_configuration

    cfg = load_scrapers_configuration(
        project_root=PROJECT_ROOT,
        config_path=PROJECT_ROOT / "configs/scrapers_expansion.yaml",
    )
    site = next(item for item in cfg.sites if item.key == "sabesp_ri")
    company_id = str(site.scraping.get("mziq_company_id", ""))
    categories = tuple(site.scraping.get("ri_categories") or ())
    since_d = date.fromisoformat(args.since[:10])
    until_d = date.fromisoformat(args.until[:10])
    timeout = 60.0
    cache_dir = PROJECT_ROOT / "outputs/campaigns/sabesp_expansao_2026/cache/sabesp_ri"

    years = list_category_years(company_id, categories, timeout=timeout)
    rows: list[dict] = []
    for year in years:
        if year < since_d.year - 1 or year > until_d.year + 1:
            continue
        try:
            docs = fetch_documents_for_year(
                company_id, year=year, categories=categories, timeout=timeout
            )
        except MziqQueryError as exc:
            rows.append({"year": year, "error": str(exc)})
            continue
        for doc in docs:
            if doc.published < since_d or doc.published > until_d:
                continue
            legacy = _legacy_file_id(doc.download_url)
            row = {
                "url": doc.download_url,
                "legacy_id": legacy,
                "file_id": doc.file_id,
                "stable_id": doc.stable_id,
                "identity_source": doc.identity_source,
                "data": doc.published.isoformat(),
                "category": doc.category_internal,
                "title": doc.title,
                "version_hint": doc.version_hint,
            }
            try:
                extracted, raw = fetch_and_extract_pdf(doc.download_url, timeout=timeout)
                persist_raw_bytes(
                    cache_dir,
                    stable_id=doc.stable_id,
                    payload=raw,
                    source_url=doc.download_url,
                )
                row["download"] = "ok"
                row["pdf_status"] = extracted.status.value
                row["text_sha256"] = extracted.text_sha256
                row["extraction"] = extracted.to_meta()
                row["eligible"] = extracted.status == PdfExtractionStatus.COMPLETE and len(
                    extracted.documental_text
                ) >= int(site.scraping.get("min_article_chars", 200))
                row["rejection"] = "" if row["eligible"] else extracted.status.value
            except Exception as exc:
                row["download"] = "error"
                row["rejection"] = str(exc)[:200]
            rows.append(row)

    payload = {
        "window": {"since": args.since, "until": args.until},
        "company_id": company_id,
        "references": rows,
        "artifact_sha256": hashlib.sha256(
            json.dumps(rows, sort_keys=True, default=str).encode()
        ).hexdigest(),
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"wrote {args.out} n={len(rows)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())