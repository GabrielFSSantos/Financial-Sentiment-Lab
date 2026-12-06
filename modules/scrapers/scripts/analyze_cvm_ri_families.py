"""Compara famílias documentais CVM × RI a partir de artefatos persistidos."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path
from typing import Any

from modules.scrapers import PROJECT_ROOT


def _norm_full(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip().lower())


def _load_sidecar_rows(run_id: str, site: str) -> list[dict[str, Any]]:
    path = (
        PROJECT_ROOT
        / "outputs/campaigns/sabesp_expansao_2026/scrape/meta/runs"
        / run_id
        / f"{site}_document_meta.jsonl"
    )
    if not path.is_file():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def _classify_relation(cvm: dict, ri: dict) -> str:
    if cvm.get("raw_sha256") and cvm.get("raw_sha256") == ri.get("raw_sha256"):
        return "exact_duplicate_raw"
    if cvm.get("text_sha256") and cvm.get("text_sha256") == ri.get("text_sha256"):
        return "exact_duplicate_text"
    cvm_text = _norm_full(cvm.get("documental_text", ""))
    ri_text = _norm_full(ri.get("documental_text", ""))
    if cvm_text and cvm_text == ri_text:
        return "mirror_equivalent"
    if cvm_text and ri_text:
        if cvm_text in ri_text or ri_text in cvm_text:
            return "related_distinct"
    prefix_match = (
        cvm_text[:240] == ri_text[:240]
        if len(cvm_text) >= 240 and len(ri_text) >= 240
        else False
    )
    if prefix_match:
        return "candidate_unconfirmed"
    return "unrelated"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cvm-artifact", type=Path, required=True)
    parser.add_argument("--ri-artifact", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()

    cvm_doc = json.loads(args.cvm_artifact.read_text(encoding="utf-8"))
    ri_doc = json.loads(args.ri-artifact.read_text(encoding="utf-8"))
    cvm_refs = {
        row.get("protocol", row.get("stable_id", "")): row for row in cvm_doc.get("documents", [])
    }
    ri_refs = {row.get("stable_id", row.get("url", "")): row for row in ri_doc.get("references", [])}

    pairs: list[dict] = []
    for cvm in cvm_doc.get("documents", []):
        for ri in ri_doc.get("references", []):
            relation = _classify_relation(cvm, ri)
            if relation == "unrelated":
                continue
            pairs.append(
                {
                    "relation": relation,
                    "cvm_protocol": cvm.get("protocol"),
                    "cvm_delivery": cvm.get("delivery_date"),
                    "ri_date": ri.get("data"),
                    "cvm_text_sha256": cvm.get("text_sha256"),
                    "ri_text_sha256": ri.get("text_sha256"),
                    "ri_file_id": ri.get("file_id"),
                    "title_ri": ri.get("title"),
                }
            )

    payload = {
        "cvm_artifact": str(args.cvm_artifact),
        "ri_artifact": str(args.ri_artifact),
        "cvm_sha256": hashlib.sha256(args.cvm_artifact.read_bytes()).hexdigest(),
        "ri_sha256": hashlib.sha256(args.ri_artifact.read_bytes()).hexdigest(),
        "pairs": pairs,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"families={len(pairs)} -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())