"""Revalida completude dos PDFs CVM sem alterar CSV histórico."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from datetime import date
from pathlib import Path

from modules.scrapers import PROJECT_ROOT
from modules.scrapers.core.cvm_ipe_catalog import iter_ipe_documents, list_ipe_zip_resources
from modules.scrapers.core.pdf import PdfExtractionStatus, extract_pdf_text


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--since", default="2024-01-01")
    parser.add_argument("--until", default="2024-03-31")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()

    cnpj = "43.776.517/0001-80"
    cache_dir = PROJECT_ROOT / "outputs/campaigns/sabesp_expansao_2026/cache/cvm_ipe"
    since_d = date.fromisoformat(args.since[:10])
    until_d = date.fromisoformat(args.until[:10])
    zip_resources = list_ipe_zip_resources(cache_dir=cache_dir)
    counts: Counter[str] = Counter()
    rows: list[dict] = []
    for ref in iter_ipe_documents(
        cnpj=cnpj,
        since=since_d,
        until=until_d,
        cache_dir=cache_dir,
        zip_resources=zip_resources,
    ):
        pdf_folder = cache_dir / "pdfs" / ref.stable_id.replace("/", "_")
        payload = b""
        if pdf_folder.is_dir():
            versions = pdf_folder / "versions.jsonl"
            if versions.is_file():
                last = [line for line in versions.read_text().splitlines() if line.strip()][-1]
                entry = json.loads(last)
                path = pdf_folder / str(entry.get("file", ""))
                if path.is_file():
                    payload = path.read_bytes()
        if not payload:
            counts["missing_raw"] += 1
            continue
        result = extract_pdf_text(payload)
        counts[result.status.value] += 1
        eligible = result.status == PdfExtractionStatus.COMPLETE
        counts["corpus_eligible" if eligible else "not_eligible"] += 1
        rows.append(
            {
                "stable_id": ref.stable_id,
                "protocol": ref.protocol,
                "delivery_date": ref.delivery_date,
                "status": result.status.value,
                "corpus_eligible": eligible,
                "documental_len": len(result.documental_text),
            }
        )
    payload_out = {
        "window": {"since": args.since, "until": args.until},
        "counts": dict(counts),
        "documents": rows,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload_out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(dict(counts), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())