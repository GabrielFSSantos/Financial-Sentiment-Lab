"""Construção do corpus/dataset candidato a partir de recoletas (sem promoção)."""

from __future__ import annotations

import glob as globmod
import hashlib
import json
from pathlib import Path
from typing import Any

from modules.datasets.corpus_quality import passes_strict_corpus_gate, read_csv_dicts
from modules.datasets.corpus_reconcile import (
    build_reconcile_inventory,
    content_fingerprint,
    normalize_url_key,
)
from modules.scrapers import PROJECT_ROOT
from modules.scrapers.schema.csv import CORPUS_COLUMNS, dedupe_key, write_csv


def _load_recollect_rows(glob_pattern: str) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    pattern = str(PROJECT_ROOT / glob_pattern) if not glob_pattern.startswith("/") else glob_pattern
    for path_str in sorted(globmod.glob(pattern, recursive=True)):
        path = Path(path_str)
        if path.suffix == ".csv":
            rows.extend(read_csv_dicts(path))
    return rows


def build_candidate_collection(
    *,
    historical_csv: Path,
    official_csv: Path | None,
    recollect_glob: str,
    out_dir: Path,
) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    hist = read_csv_dicts(historical_csv)
    official_urls: set[str] = set()
    if official_csv and official_csv.is_file():
        official_urls = {normalize_url_key(r.get("url", "")) for r in read_csv_dicts(official_csv)}
    recollect = _load_recollect_rows(recollect_glob)

    inventory = build_reconcile_inventory(hist, recollect, official_urls=official_urls)

    quarantine: list[dict[str, str]] = []
    accepted: list[dict[str, str]] = []
    for row in recollect:
        url = normalize_url_key(row.get("url", ""))
        if url in official_urls:
            continue
        title = str(row.get("titulo", ""))
        body = str(row.get("noticia", ""))
        if not passes_strict_corpus_gate(title, body, url=row.get("url", "")):
            quarantine.append({**row, "quarantine_reason": "quality_gate"})
            continue
        if title.strip() and (not body or body.strip() == title.strip()):
            quarantine.append({**row, "quarantine_reason": "title_only"})
            continue
        accepted.append(row)

    seen: set[str] = set()
    unique: list[dict[str, str]] = []
    for row in accepted:
        key = dedupe_key(row) or content_fingerprint(row)
        if key in seen:
            continue
        seen.add(key)
        unique.append({col: row.get(col, "") for col in CORPUS_COLUMNS})

    csv_path = out_dir / "corpus_candidate_v1.csv"
    jsonl_path = out_dir / "corpus_candidate_v1.jsonl"
    write_csv(csv_path, unique)
    with jsonl_path.open("w", encoding="utf-8") as fh:
        for row in unique:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")

    try:
        csv_rel = str(csv_path.relative_to(PROJECT_ROOT))
    except ValueError:
        csv_rel = str(csv_path)
    manifest = {
        "schema_version": "candidate_collection_1",
        "n_historical": len(hist),
        "n_recollect_raw": len(recollect),
        "n_accepted": len(unique),
        "n_quarantine": len(quarantine),
        "corpus_candidate_csv": csv_rel,
        "corpus_candidate_sha256": hashlib.sha256(csv_path.read_bytes()).hexdigest(),
        "inventory_sha256": hashlib.sha256(
            json.dumps(inventory, sort_keys=True).encode()
        ).hexdigest(),
        "inventory_summary": inventory.get("summary", {}),
    }
    (out_dir / "candidate_manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    (out_dir / "reconcile_inventory.json").write_text(
        json.dumps(inventory, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    if quarantine:
        (out_dir / "quarantine.jsonl").write_text(
            "\n".join(json.dumps(row, ensure_ascii=False) for row in quarantine) + "\n",
            encoding="utf-8",
        )

    return manifest