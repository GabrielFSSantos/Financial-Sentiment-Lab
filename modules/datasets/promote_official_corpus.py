"""Promoção explícita do candidato validado para release oficial v2 (DR-037)."""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from modules.common.paths import PROJECT_ROOT
from modules.datasets.candidate_acceptance import audit_candidate_build
from modules.datasets.corpus_quality import read_csv_dicts
from modules.datasets.corpus_schema import (
    ELIGIBILITY_RULES_VERSION,
    LEGACY_STRICT_COLUMNS,
    QUALITY_RULES_VERSION,
    CanonicalArticle,
    write_canonical_jsonl,
)
from modules.datasets.freeze_corpus import build_inventory, write_csv_dicts
from modules.datasets.official_corpus import default_release_dir, load_official_manifest, verify_official_release


CORPUS_OFFICIAL_V2_VERSION = "corpus_official_v2_20261202"


def _dedupe_ids_from_build(build_dir: Path) -> list[str]:
    dup_path = build_dir / "duplicates_content.jsonl"
    if not dup_path.is_file():
        return []
    out: list[str] = []
    for line in dup_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        obj = json.loads(line)
        if obj.get("id"):
            out.append(str(obj["id"]))
    return sorted(set(out))


def _git_head() -> str:
    try:
        out = subprocess.check_output(
            ["git", "-C", str(PROJECT_ROOT), "rev-parse", "HEAD"],
            text=True,
            stderr=subprocess.DEVNULL,
        )
        return out.strip()
    except (subprocess.CalledProcessError, FileNotFoundError):
        return ""


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _body_sha(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


def candidate_build_dir(build_id: str) -> Path:
    root = PROJECT_ROOT / "data/campaigns/sabesp_scraper_validation/datasets/candidates"
    return root / build_id


def promote_from_candidate(
    build_id: str,
    *,
    corpus_version: str = CORPUS_OFFICIAL_V2_VERSION,
    release_dir: Path | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """
    Gera artefatos v2 em release_dir sem alterar manifesto v1 congelado.
    Exige accept-candidate-build ok no build.
    """
    release_dir = release_dir or default_release_dir()
    build_dir = candidate_build_dir(build_id)
    if not build_dir.is_dir():
        raise FileNotFoundError(build_dir)

    acceptance = audit_candidate_build(build_dir)
    if not acceptance.get("ok"):
        raise RuntimeError(f"build {build_id} não passou em accept-candidate-build")

    con_csv = build_dir / "consolidated" / "corpus_candidate_consolidated_v1.csv"
    con_jsonl = build_dir / "consolidated" / "corpus_candidate_consolidated_v1.jsonl"
    build_manifest_path = build_dir / "build_manifest.json"
    build_manifest = json.loads(build_manifest_path.read_text(encoding="utf-8"))

    rows = read_csv_dicts(con_csv)
    if len(rows) != 576:
        raise RuntimeError(f"consolidado={len(rows)} esperado 576")
    ids = [r.get("id", "") for r in rows]
    if len(set(ids)) != len(ids):
        raise RuntimeError("IDs duplicados no consolidado")

    v1_manifest = load_official_manifest()
    v1_check = verify_official_release(release_dir)
    if not v1_check.get("ok"):
        raise RuntimeError(f"v1 não verificável: {v1_check}")

    v1_csv = release_dir / "corpus_official_v1.csv"
    v1_rows = read_csv_dicts(v1_csv)
    v1_ids = {r["id"] for r in v1_rows}
    con_id_set = set(ids)
    dedupe_ids = _dedupe_ids_from_build(build_dir)
    missing_from_v1 = sorted(v1_ids - con_id_set)
    n_dedupe = int((build_manifest.get("exclusion_counts") or {}).get("dedupe_content", 0) or 0)
    expected_v1_in_con = len(v1_ids) - max(0, n_dedupe)
    v1_present = len(v1_ids & con_id_set)
    if v1_present != expected_v1_in_con:
        raise RuntimeError(f"v1 no consolidado: {v1_present} != esperado {expected_v1_in_con}")
    if missing_from_v1 and set(missing_from_v1) != set(dedupe_ids):
        raise RuntimeError(
            f"ausentes v1 no consolidado {missing_from_v1} != dedupe documentado {dedupe_ids}"
        )

    v2_manifest_name = "corpus_official_manifest_v2.json"
    v2_manifest_path = release_dir / v2_manifest_name
    if v2_manifest_path.is_file():
        existing_v2 = json.loads(v2_manifest_path.read_text(encoding="utf-8"))
        if existing_v2.get("status") == "frozen" and not dry_run:
            raise RuntimeError(
                "release v2 já congelada — arquivar antes de re-promover "
                f"({v2_manifest_path})"
            )

    csv_name = "corpus_official_v2.csv"
    jsonl_name = "corpus_official_v2.jsonl"
    inv_name = "corpus_official_v2_inventory.jsonl"
    csv_out = release_dir / csv_name
    jsonl_out = release_dir / jsonl_name
    inv_out = release_dir / inv_name

    inventory = build_inventory(rows)

    articles: list[CanonicalArticle] = []
    for r in rows:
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
                extraction_status="candidate_promotion_v2",
                quality_status="evaluable",
                eligibility_status="keep",
                run_id=build_id,
                extra={
                    "empresa": r.get("empresa", ""),
                    "setor": r.get("setor", ""),
                    "ticker": r.get("ticker", ""),
                },
            )
        )

    promotion_report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "build_id": build_id,
        "candidate_acceptance_ok": True,
        "n_consolidated": len(rows),
        "n_v1_ids_preserved_less_dedupe": v1_present,
        "n_incremental_in_build": int(build_manifest.get("n_incremental", 0) or 0),
        "n_new_vs_v1": len(con_id_set - v1_ids),
        "v1_manifest_sha256": v1_check.get("manifest_sha256"),
    }

    if dry_run:
        return {"dry_run": True, **promotion_report}

    release_dir.mkdir(parents=True, exist_ok=True)
    write_csv_dicts(csv_out, rows, LEGACY_STRICT_COLUMNS)
    write_canonical_jsonl(jsonl_out, articles)
    with inv_out.open("w", encoding="utf-8") as fh:
        for item in inventory:
            fh.write(json.dumps(item, ensure_ascii=False) + "\n")

    sidecar_src = PROJECT_ROOT / "outputs/campaigns/sabesp_scraper_validation/acceptance_sidecar"
    relations_out = release_dir / "entity_relations_official_v2.jsonl"
    sidecar_file = sidecar_src / "entity_relations_from_consolidated.jsonl"
    if sidecar_file.is_file():
        shutil.copy2(sidecar_file, relations_out)
    else:
        from modules.datasets.candidate_acceptance import write_entity_relations_sidecar

        meta = write_entity_relations_sidecar(rows, sidecar_dir=sidecar_src)
        shutil.copy2(Path(meta["path"]), relations_out)

    dup_src = build_dir / "duplicates_content.jsonl"
    if dup_src.is_file():
        shutil.copy2(dup_src, release_dir / "duplicates_content_v2.jsonl")

    manifest_v2 = {
        "generated_at": promotion_report["generated_at"],
        "status": "frozen",
        "corpus_official_version": corpus_version,
        "supersedes_release": v1_manifest.get("corpus_official_version"),
        "prior_manifest_v1_sha256": v1_check.get("manifest_sha256"),
        "candidate_build_id": build_id,
        "candidate_build_manifest_sha256": _sha256_file(build_manifest_path),
        "source_consolidated_csv": str(con_csv.relative_to(PROJECT_ROOT)),
        "source_consolidated_sha256": _sha256_file(con_csv),
        "artifact_csv": csv_name,
        "artifact_jsonl": jsonl_name,
        "artifact_inventory": inv_name,
        "artifact_entity_relations": relations_out.name,
        "artifact_csv_sha256": _sha256_file(csv_out),
        "artifact_jsonl_sha256": _sha256_file(jsonl_out),
        "artifact_inventory_sha256": _sha256_file(inv_out),
        "n_official": len(rows),
        "n_v1_lineage_preserved": v1_present,
        "n_incremental_lineage": int(build_manifest.get("n_incremental", 0) or 0),
        "composition_note": "502 v1 − dedupe + 75 incrementais = 576 (build 20261202_final_exec)",
        "quality_rules_version": QUALITY_RULES_VERSION,
        "eligibility_rules_version": ELIGIBILITY_RULES_VERSION,
        "git_head": _git_head(),
        "promote_automatically": False,
        "promotion_decision": "pesquisador_autorizado_20261202",
        "methodological_signoff_orientador": "pending",
        "active_campaign_pointer": False,
        "note": "v2 preparada; campaign.yaml permanece v1 até onda E.",
        "acceptance_ok": bool(acceptance.get("ok")),
        "dedupe_ids_documented": dedupe_ids,
    }
    v2_manifest_path.write_text(json.dumps(manifest_v2, ensure_ascii=False, indent=2), encoding="utf-8")

    verify_v2 = verify_official_release(release_dir, corpus_version="v2")
    if not verify_v2.get("ok"):
        raise RuntimeError(f"v2 verify failed: {verify_v2}")

    return {
        "ok": True,
        "release_dir": str(release_dir),
        "corpus_official_version": corpus_version,
        "manifest_v2": str(v2_manifest_path),
        "verify_v2": verify_v2,
        **promotion_report,
    }