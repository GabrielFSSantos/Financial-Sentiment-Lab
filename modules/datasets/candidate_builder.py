"""Construção incremental, consolidada e dataset candidato (sem promoção)."""

from __future__ import annotations

import glob as globmod
import hashlib
import json
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from modules.datasets.annotation_eligibility import assess_annotation_focus, campaign_status
from modules.datasets.corpus_quality import assess_text, passes_strict_corpus_gate, read_csv_dicts
from modules.datasets.corpus_reconcile import (
    build_reconcile_inventory,
    content_fingerprint,
    normalize_url_key,
)
from modules.datasets.corpus_schema import (
    ELIGIBILITY_RULES_VERSION,
    QUALITY_RULES_VERSION,
    CanonicalArticle,
    write_canonical_jsonl,
)
from modules.datasets.freeze_corpus import classify_row
from modules.scrapers import PROJECT_ROOT
from modules.scrapers.schema.csv import CORPUS_COLUMNS, dedupe_key, write_csv


Phase = Literal["partial", "final"]


@dataclass(frozen=True)
class CandidateBuildOptions:
    historical_csv: Path
    official_csv: Path
    recollect_glob: str
    out_dir: Path
    phase: Phase = "partial"
    campaign_id: str = "sabesp_scraper_validation"
    run_id: str = ""
    build_id: str = ""
    allow_overwrite: bool = False
    matrix_validation: dict[str, Any] | None = None
    entity_relations_path: Path | None = None
    directed_recovery_manifest: Path | None = None


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: Path) -> str:
    return _sha256_bytes(path.read_bytes())


def _relative(path: Path) -> str:
    try:
        return str(path.relative_to(PROJECT_ROOT))
    except ValueError:
        return str(path)


def _load_recollect_rows(glob_pattern: str) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    pattern = str(PROJECT_ROOT / glob_pattern) if not glob_pattern.startswith("/") else glob_pattern
    for path_str in sorted(globmod.glob(pattern, recursive=True)):
        path = Path(path_str)
        if path.suffix == ".csv" and path.is_file():
            rows.extend(read_csv_dicts(path))
    return rows


def _canonical_recollect_row(rows: list[dict[str, str]]) -> dict[str, str]:
    """Escolha determinística (id/url), sem maximizar comprimento."""
    return sorted(
        rows,
        key=lambda r: (str(r.get("id", "")), normalize_url_key(r.get("url", ""))),
    )[0]


def _recollect_row_hashes(rows: list[dict[str, str]]) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    for r in rows:
        out.append(
            {
                "id": r.get("id", ""),
                "url": r.get("url", ""),
                "content_sha256": content_fingerprint(r),
            }
        )
    return out


def _classify_recollect_row(row: dict[str, str]) -> dict[str, Any]:
    tit = row.get("titulo", "")
    body = row.get("noticia", "")
    fonte = row.get("fonte", "")
    url = row.get("url", "")
    q = assess_text(tit, body, fonte=fonte, url=url)
    v = assess_annotation_focus(tit, body, fonte=fonte, url=url)
    eligible = campaign_status(v) == "keep"
    strict_ok = passes_strict_corpus_gate(tit, body, url=url)
    title_only = bool(tit.strip()) and (not body.strip() or body.strip() == tit.strip())
    return {
        "quality_evaluable": q.evaluable_for_annotation,
        "quality_flags": list(q.flags),
        "eligibility_keep": eligible,
        "eligibility_reason": v.reason_code or "",
        "strict_gate": strict_ok,
        "title_only": title_only,
    }


def _legacy_row_copy(row: dict[str, str]) -> dict[str, str]:
    return {col: str(row.get(col, "")) for col in CORPUS_COLUMNS}


def _write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")


def build_candidate_collection(
    *,
    historical_csv: Path,
    official_csv: Path,
    recollect_glob: str,
    out_dir: Path,
    phase: Phase = "partial",
    campaign_id: str = "sabesp_scraper_validation",
    run_id: str = "",
    build_id: str = "",
) -> dict[str, Any]:
    if not official_csv.is_file():
        raise FileNotFoundError(f"corpus oficial obrigatório: {official_csv}")
    opts = CandidateBuildOptions(
        historical_csv=historical_csv,
        official_csv=official_csv,
        recollect_glob=recollect_glob,
        out_dir=out_dir,
        phase=phase,
        campaign_id=campaign_id,
        run_id=run_id,
        build_id=build_id,
    )
    return build_candidate_artifacts(opts)


def build_candidate_artifacts(opts: CandidateBuildOptions) -> dict[str, Any]:
    if not opts.historical_csv.is_file():
        raise FileNotFoundError(f"histórico ausente: {opts.historical_csv}")
    if not opts.official_csv.is_file():
        raise FileNotFoundError(f"corpus oficial obrigatório ausente: {opts.official_csv}")

    out_dir = opts.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    hist = read_csv_dicts(opts.historical_csv)
    official_rows = read_csv_dicts(opts.official_csv)
    recollect = _load_recollect_rows(opts.recollect_glob)

    official_urls = {normalize_url_key(r.get("url", "")) for r in official_rows if r.get("url")}
    official_ids = {r.get("id", "") for r in official_rows if r.get("id")}
    hist_by_url: dict[str, dict[str, str]] = {}
    for row in hist:
        url = normalize_url_key(row.get("url", ""))
        if url:
            hist_by_url.setdefault(url, row)

    inventory = build_reconcile_inventory(hist, recollect, official_urls=official_urls)

    ledger: list[dict[str, Any]] = []
    quarantine: list[dict[str, str]] = []
    exclusion_counts: Counter[str] = Counter()

    consolidated: list[dict[str, str]] = []
    seen_consolidated: set[str] = set()
    seen_content: set[str] = set()
    revisions_parallel: list[dict[str, Any]] = []
    duplicates_map: list[dict[str, str]] = []

    def add_consolidated(row: dict[str, str], *, provenance: str, decision: str) -> None:
        cfp = content_fingerprint(row)
        if cfp in seen_content:
            duplicates_map.append(
                {
                    "id": row.get("id", ""),
                    "url": row.get("url", ""),
                    "content_sha256": cfp,
                    "reason": "duplicate_content",
                }
            )
            exclusion_counts["dedupe_content"] += 1
            return
        key = dedupe_key(row) or cfp or normalize_url_key(row.get("url", ""))
        if key in seen_consolidated:
            exclusion_counts["dedupe_consolidated"] += 1
            ledger.append(
                {
                    "id": row.get("id", ""),
                    "url": row.get("url", ""),
                    "layer": "consolidated",
                    "decision": "skip_duplicate",
                    "provenance": provenance,
                    "reason": decision,
                }
            )
            return
        seen_consolidated.add(key)
        seen_content.add(cfp)
        consolidated.append(_legacy_row_copy(row))
        ledger.append(
            {
                "id": row.get("id", ""),
                "url": row.get("url", ""),
                "layer": "consolidated",
                "decision": "include",
                "provenance": provenance,
                "reason": decision,
            }
        )

    for row in official_rows:
        add_consolidated(row, provenance="official_frozen", decision="official_release")

    for row in hist:
        rid = row.get("id", "")
        url = normalize_url_key(row.get("url", ""))
        if rid in official_ids or url in official_urls:
            exclusion_counts["historical_already_in_official"] += 1
            continue
        meta = classify_row(row)
        if meta["decision"] == "include":
            add_consolidated(row, provenance="historical_valid", decision="historical_eligible")
        else:
            exclusion_counts[f"historical_{meta['decision']}"] += 1
            quarantine.append(
                {
                    **_legacy_row_copy(row),
                    "quarantine_reason": meta["decision"],
                    "reason_codes": meta.get("reason_codes", ""),
                }
            )
            ledger.append(
                {
                    "id": rid,
                    "url": row.get("url", ""),
                    "layer": "historical",
                    "decision": meta["decision"],
                    "provenance": "historical_strict",
                    "reason": meta.get("reason_codes", ""),
                }
            )

    rec_by_url: dict[str, list[dict[str, str]]] = {}
    for row in recollect:
        url = normalize_url_key(row.get("url", ""))
        if not url:
            exclusion_counts["recollect_missing_url"] += 1
            continue
        rec_by_url.setdefault(url, []).append(row)

    incremental: list[dict[str, str]] = []
    incremental_meta: list[dict[str, Any]] = []

    for url, rows in sorted(rec_by_url.items()):
        best = _canonical_recollect_row(rows)
        row_hashes = _recollect_row_hashes(rows)
        clf = _classify_recollect_row(best)
        hrow = hist_by_url.get(url)
        on_official = url in official_urls

        if on_official:
            exclusion_counts["incremental_skip_official_url"] += 1
            ledger.append(
                {
                    "id": best.get("id", ""),
                    "url": url,
                    "layer": "incremental",
                    "decision": "skip_official_mirror",
                    "provenance": "recollect",
                    "reason": "url_in_official_corpus",
                }
            )
            continue

        if hrow is not None:
            hf = content_fingerprint(hrow)
            rf = content_fingerprint(best)
            if hf == rf:
                exclusion_counts["incremental_same_as_historical"] += 1
                ledger.append(
                    {
                        "id": best.get("id", ""),
                        "url": url,
                        "layer": "incremental",
                        "decision": "skip_unchanged",
                        "provenance": "recollect",
                        "reason": "same_url_same_body",
                    }
                )
                continue
            hist_title_only = bool(hrow.get("titulo", "").strip()) and (
                not hrow.get("noticia", "").strip()
                or hrow.get("noticia", "").strip() == hrow.get("titulo", "").strip()
            )
            if hist_title_only:
                if (
                    clf["quality_evaluable"]
                    and not clf["title_only"]
                    and clf["eligibility_keep"]
                    and clf["strict_gate"]
                ):
                    exclusion_counts["incremental_recovered_parallel"] += 1
                    incremental.append(_legacy_row_copy(best))
                    incremental_meta.append(
                        {
                            "url": url,
                            "relation": "same_url_incomplete_hist",
                            "promote_to_consolidated": False,
                            "variants": row_hashes,
                        }
                    )
                    ledger.append(
                        {
                            "id": best.get("id", ""),
                            "url": url,
                            "layer": "incremental",
                            "decision": "include_recovered_parallel",
                            "provenance": "recollect",
                            "reason": "does_not_replace_historical_in_consolidated",
                        }
                    )
                else:
                    exclusion_counts["incremental_recovered_rejected"] += 1
                    quarantine.append(
                        {
                            **_legacy_row_copy(best),
                            "quarantine_reason": "recovered_failed_gates",
                        }
                    )
                continue
            exclusion_counts["incremental_historical_changed_no_replace"] += 1
            revisions_parallel.append(
                {
                    "url": url,
                    "historical_id": hrow.get("id", ""),
                    "recollect_id": best.get("id", ""),
                    "content_sha256_historical": hf,
                    "content_sha256_recollect": rf,
                    "variants": row_hashes,
                    "decision": "parallel_revision_no_auto_replace",
                }
            )
            ledger.append(
                {
                    "id": best.get("id", ""),
                    "url": url,
                    "layer": "incremental",
                    "decision": "parallel_revision",
                    "provenance": "recollect",
                    "reason": "same_url_changed",
                }
            )
            continue

        if not clf["strict_gate"]:
            exclusion_counts["incremental_quality_gate"] += 1
            quarantine.append({**_legacy_row_copy(best), "quarantine_reason": "quality_gate"})
            continue
        if clf["title_only"]:
            exclusion_counts["incremental_title_only"] += 1
            quarantine.append({**_legacy_row_copy(best), "quarantine_reason": "title_only"})
            continue
        if not clf["quality_evaluable"]:
            exclusion_counts["incremental_quality_not_evaluable"] += 1
            quarantine.append(
                {
                    **_legacy_row_copy(best),
                    "quarantine_reason": "quality_not_evaluable",
                    "quality_flags": ",".join(clf["quality_flags"]),
                }
            )
            continue
        if not clf["eligibility_keep"]:
            exclusion_counts["incremental_eligibility"] += 1
            quarantine.append(
                {
                    **_legacy_row_copy(best),
                    "quarantine_reason": "eligibility",
                    "reason_code": clf["eligibility_reason"],
                }
            )
            continue

        incremental.append(_legacy_row_copy(best))
        incremental_meta.append({"url": url, "relation": "new_url", "promote_to_consolidated": True})
        exclusion_counts["incremental_accepted_new_url"] += 1
        ledger.append(
            {
                "id": best.get("id", ""),
                "url": url,
                "layer": "incremental",
                "decision": "include_new_url",
                "provenance": "recollect",
                "reason": "new_url_eligible",
            }
        )
        add_consolidated(best, provenance="recollect_new", decision="new_url_eligible")

    inc_dir = out_dir / "incremental"
    con_dir = out_dir / "consolidated"
    ds_dir = out_dir / "dataset"
    inc_dir.mkdir(parents=True, exist_ok=True)
    con_dir.mkdir(parents=True, exist_ok=True)
    ds_dir.mkdir(parents=True, exist_ok=True)

    inc_csv = inc_dir / "corpus_incremental_v1.csv"
    inc_jsonl = inc_dir / "corpus_incremental_v1.jsonl"
    write_csv(inc_csv, incremental)
    _write_jsonl(inc_jsonl, incremental)

    con_csv = con_dir / "corpus_candidate_consolidated_v1.csv"
    con_jsonl = con_dir / "corpus_candidate_consolidated_v1.jsonl"
    write_csv(con_csv, consolidated)
    _write_jsonl(con_jsonl, consolidated)

    canonical: list[CanonicalArticle] = []
    for row in consolidated:
        body = row.get("noticia", "")
        canonical.append(
            CanonicalArticle(
                article_id=row.get("id", ""),
                legacy_id=row.get("id", ""),
                title=row.get("titulo", ""),
                body_clean=body,
                source=row.get("fonte", ""),
                published_at=row.get("data", ""),
                original_url=row.get("url", ""),
                raw_sha256=_sha256_bytes(body.encode("utf-8")),
                clean_text_sha256=_sha256_bytes(body.encode("utf-8")),
                extraction_status=f"candidate_{opts.phase}",
                eligibility_status="keep",
                extra={
                    "empresa": row.get("empresa", ""),
                    "setor": row.get("setor", ""),
                    "ticker": row.get("ticker", ""),
                },
            )
        )
    ds_path = ds_dir / "dataset_candidate_v1.jsonl"
    write_canonical_jsonl(ds_path, canonical)

    recollect_files: dict[str, str] = {}
    pattern = (
        str(PROJECT_ROOT / opts.recollect_glob)
        if not opts.recollect_glob.startswith("/")
        else opts.recollect_glob
    )
    for path_str in sorted(globmod.glob(pattern, recursive=True)):
        p = Path(path_str)
        if p.suffix == ".csv" and p.is_file():
            recollect_files[_relative(p)] = _sha256_file(p)

    input_manifest = {
        "historical_csv": _relative(opts.historical_csv),
        "historical_sha256": _sha256_file(opts.historical_csv),
        "official_csv": _relative(opts.official_csv),
        "official_sha256": _sha256_file(opts.official_csv),
        "n_recollect_raw": len(recollect),
        "recollect_glob": opts.recollect_glob,
        "recollect_csv_sha256": recollect_files,
        "quality_rules_version": QUALITY_RULES_VERSION,
        "eligibility_rules_version": ELIGIBILITY_RULES_VERSION,
    }

    manifest = {
        "schema_version": "candidate_build_2",
        "phase": opts.phase,
        "campaign_id": opts.campaign_id,
        "run_id": opts.run_id,
        "build_id": opts.build_id or out_dir.name,
        "n_historical": len(hist),
        "n_official": len(official_rows),
        "n_recollect_raw": len(recollect),
        "n_consolidated": len(consolidated),
        "n_incremental": len(incremental),
        "n_quarantine": len(quarantine),
        "exclusion_counts": dict(sorted(exclusion_counts.items())),
        "incremental_meta": incremental_meta,
        "n_revisions_parallel": len(revisions_parallel),
        "n_duplicate_content_skipped": len(duplicates_map),
        "matrix_validation": opts.matrix_validation or {},
        "inventory_summary": inventory.get("summary", {}),
        "paths": {
            "incremental_csv": _relative(inc_csv),
            "consolidated_csv": _relative(con_csv),
            "dataset_jsonl": _relative(ds_path),
        },
        "hashes": {
            "consolidated_csv_sha256": _sha256_file(con_csv),
            "incremental_csv_sha256": _sha256_file(inc_csv),
            "dataset_jsonl_sha256": _sha256_file(ds_path),
            "inventory_sha256": _sha256_bytes(
                json.dumps(inventory, sort_keys=True).encode()
            ),
        },
        "inputs": input_manifest,
        "prior_preliminary_note": (
            "A pasta corpus_candidate_v1 (693 aceitos URL-only) permanece como evidência "
            "parcial pré-correção; não usar como corpus consolidado."
        ),
    }

    (out_dir / "build_manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    (out_dir / "reconcile_inventory.json").write_text(
        json.dumps(inventory, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    _write_jsonl(out_dir / "decision_ledger.jsonl", ledger)
    if quarantine:
        _write_jsonl(out_dir / "quarantine.jsonl", [dict(r) for r in quarantine])
    if revisions_parallel:
        _write_jsonl(out_dir / "revisions_parallel.jsonl", revisions_parallel)
    if duplicates_map:
        _write_jsonl(out_dir / "duplicates_content.jsonl", duplicates_map)

    rel_src = opts.entity_relations_path
    if rel_src and rel_src.is_file():
        rel_dir = out_dir / "entity_relations"
        rel_dir.mkdir(parents=True, exist_ok=True)
        rel_dst = rel_dir / "entity_relations.jsonl"
        rel_dst.write_bytes(rel_src.read_bytes())
        manifest["hashes"]["entity_relations_sha256"] = _sha256_file(rel_dst)
        manifest["paths"]["entity_relations"] = _relative(rel_dst)

    if opts.directed_recovery_manifest and opts.directed_recovery_manifest.is_file():
        manifest["directed_recovery"] = json.loads(
            opts.directed_recovery_manifest.read_text(encoding="utf-8")
        )
        manifest["paths"]["directed_recovery"] = _relative(opts.directed_recovery_manifest)

    (out_dir / "build_manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    return manifest