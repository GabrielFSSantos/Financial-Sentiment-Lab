"""Congelamento do corpus oficial Sabesp a partir do strict histórico (DR-037)."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from modules.datasets.annotation_eligibility import assess_annotation_focus, campaign_status
from modules.datasets.corpus_layers import build_layer_counts
import csv

from modules.common.paths import PROJECT_ROOT
from modules.datasets.corpus_quality import assess_text, read_csv_dicts
from modules.datasets.corpus_schema import (
    CORPUS_OFFICIAL_VERSION,
    ELIGIBILITY_RULES_VERSION,
    LEGACY_STRICT_COLUMNS,
    QUALITY_RULES_VERSION,
    CanonicalArticle,
    export_legacy_row,
    write_canonical_jsonl,
)
from modules.datasets.exposure_policy import load_blocks_evaluation


def write_csv_dicts(path: Path, rows: list[dict[str, str]], cols: tuple[str, ...]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(cols), extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def _body_sha(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


def classify_row(row: dict[str, str]) -> dict[str, Any]:
    tit = row.get("titulo", "")
    body = row.get("noticia", "")
    fonte = row.get("fonte", "")
    url = row.get("url", "")
    q = assess_text(tit, body, fonte=fonte, url=url)
    v = assess_annotation_focus(tit, body, fonte=fonte, url=url)
    cs = campaign_status(v)
    if not q.evaluable_for_annotation:
        layer = "quarantine"
        decision = "quarantine_quality"
        reason = ",".join(q.flags or ["quality_rejected"])
    elif cs != "keep":
        layer = "quarantine"
        decision = "quarantine_eligibility"
        reason = v.reason_code or cs
    else:
        layer = "corpus_official"
        decision = "include"
        reason = ""
    return {
        "id": row.get("id", ""),
        "layer": layer,
        "decision": decision,
        "reason_codes": reason,
        "quality_evaluable": q.evaluable_for_annotation,
        "eligibility_status": cs,
        "extraction_status": "historical_strict",
    }


def build_inventory(rows: list[dict[str, str]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for r in rows:
        meta = classify_row(r)
        meta["fonte"] = r.get("fonte", "")
        meta["data"] = (r.get("data") or "")[:10]
        meta["body_sha256"] = _body_sha(r.get("noticia", ""))
        out.append(meta)
    return out


def freeze_from_strict(
    strict_csv: Path,
    *,
    release_dir: Path,
    exposure_registry: Path | None = None,
    git_head: str = "",
    force: bool = False,
) -> dict[str, Any]:
    rows = read_csv_dicts(strict_csv)
    strict_sha = hashlib.sha256(strict_csv.read_bytes()).hexdigest()
    inventory = build_inventory(rows)
    include_ids = {m["id"] for m in inventory if m["decision"] == "include"}
    official_rows = [r for r in rows if r.get("id") in include_ids]

    blocks: frozenset[str] = frozenset()
    if exposure_registry and exposure_registry.is_file():
        blocks = load_blocks_evaluation(exposure_registry, required=False)
    hold_csv = PROJECT_ROOT / "outputs/corpus_inventory/iti_v2_p02/holdout_news_ids.csv"
    holdout: frozenset[str] = frozenset()
    if hold_csv.is_file():
        holdout = frozenset(
            r.get("id", r.get("news_id", ""))
            for r in read_csv_dicts(hold_csv)
            if r.get("id") or r.get("news_id")
        )
    layers = build_layer_counts(rows, blocks_only=blocks, holdout=holdout)

    release_dir.mkdir(parents=True, exist_ok=True)
    manifest_out = release_dir / "corpus_official_manifest.json"
    if manifest_out.is_file() and not force:
        existing = json.loads(manifest_out.read_text(encoding="utf-8"))
        if existing.get("status") == "frozen":
            raise RuntimeError(
                "release já congelada — use --force para candidata nova ou outro --release-dir"
            )
    csv_out = release_dir / "corpus_official_v1.csv"
    jsonl_out = release_dir / "corpus_official_v1.jsonl"
    inv_out = release_dir / "corpus_official_inventory.jsonl"

    write_csv_dicts(csv_out, official_rows, LEGACY_STRICT_COLUMNS)

    articles: list[CanonicalArticle] = []
    for r in official_rows:
        body = r.get("noticia", "")
        articles.append(
            CanonicalArticle(
                article_id=r["id"],
                legacy_id=r["id"],
                title=r.get("titulo", ""),
                body_clean=body,
                source=r.get("fonte", ""),
                published_at=(r.get("data") or "")[:10],
                original_url=r.get("url", ""),
                clean_text_sha256=_body_sha(body),
                extraction_status="historical_strict",
                quality_status="evaluable",
                eligibility_status="keep",
                run_id="freeze_v1",
                extra={
                    "empresa": r.get("empresa", ""),
                    "setor": r.get("setor", ""),
                    "ticker": r.get("ticker", ""),
                },
            )
        )
    write_canonical_jsonl(jsonl_out, articles)

    with inv_out.open("w", encoding="utf-8") as fh:
        for item in inventory:
            fh.write(json.dumps(item, ensure_ascii=False) + "\n")

    manifest = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "status": "frozen",
        "corpus_official_version": CORPUS_OFFICIAL_VERSION,
        "source_strict_path": str(strict_csv),
        "source_strict_sha256": strict_sha,
        "artifact_csv": str(csv_out.name),
        "artifact_jsonl": str(jsonl_out.name),
        "artifact_inventory": str(inv_out.name),
        "artifact_csv_sha256": hashlib.sha256(csv_out.read_bytes()).hexdigest(),
        "artifact_jsonl_sha256": hashlib.sha256(jsonl_out.read_bytes()).hexdigest(),
        "artifact_inventory_sha256": hashlib.sha256(inv_out.read_bytes()).hexdigest(),
        "n_strict": len(rows),
        "n_official": len(official_rows),
        "n_quarantine": len(rows) - len(official_rows),
        "quality_rules_version": QUALITY_RULES_VERSION,
        "eligibility_rules_version": ELIGIBILITY_RULES_VERSION,
        "layers": layers.to_dict(),
        "git_head": git_head,
        "promote_automatically": False,
        "note": "Congelado do acervo histórico; recoleta não altera este manifesto (DR-037).",
    }
    manifest_out.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest