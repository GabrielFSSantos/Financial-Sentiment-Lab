"""Preparação B58: instrumentos humanos, importação e métricas P6."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from pathlib import Path
from typing import Any

from modules.datasets.annotation_eligibility import frozen_text_sha256
from modules.datasets.scientific_corpus_views import _lookup_csv_row
from modules.scrapers import PROJECT_ROOT
from modules.scrapers.human_review.contracts import TASK_CONTRACTS, completion_state

_DEFAULT_PERTINENCE_ROOT = (
    Path.home() / ".local/state/financial-sentiment-lab/pertinence"
)
_DEFAULT_BENCHMARK_ROOT = (
    Path.home() / ".local/state/financial-sentiment-lab/benchmark_human"
)

PERTINENCE_DECISION_VALUES = frozenset(
    {"eligible", "not_eligible", "review_required", "abstain"}
)

BENCHMARK_EDITORIAL_FIELDS = frozenset(
    {
        "identity_confirmed",
        "editorial_complete",
        "pertinence",
        "access",
        "date_confirmed",
        "issues",
        "notes",
        "reviewer",
        "abstention",
    }
)

INSTRUMENT_IMMUTABLE_KEYS = frozenset(
    {
        "task_id",
        "document_id",
        "source",
        "benchmark_set",
        "protocol",
        "instrument",
        "human_review_required",
        "frozen_review_text",
        "frozen_review_text_sha256",
        "extracted_title",
        "extracted_body",
        "title",
        "frozen",
        "independence_proven",
        "response_field_names",
    }
)

MANDATORY_FOURTEEN = (
    "g1_economia",
    "infomoney",
    "money_times",
    "valor",
    "exame",
    "agencia_brasil",
    "midia_ninja",
    "agencia_publica",
    "sabesp_noticias",
    "sabesp_ri",
    "arsesp",
    "cetesb",
    "mp_sp",
    "cvm_ipe",
)

CVM_FREEZE_PATH = (
    PROJECT_ROOT / "docs/research_trail/benchmark_independent_freeze_cvm_20261210.json"
)


def _sha_ids(ids: list[str]) -> str:
    return hashlib.sha256("|".join(sorted(ids)).encode()).hexdigest()


def _select_document_ids(
    rows: list[dict[str, Any]],
    *,
    n_target: int,
    seed: str,
) -> list[str]:
    ids = sorted({str(r.get("id")) for r in rows if r.get("id")})
    if len(ids) <= n_target:
        return ids
    scored = [
        (hashlib.sha256(f"{seed}|{doc_id}".encode()).hexdigest(), doc_id) for doc_id in ids
    ]
    scored.sort()
    return [doc_id for _, doc_id in scored[:n_target]]


def _parse_abstention_flag(value: Any) -> bool:
    if value is None or value == "":
        return False
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value) and value != 0
    text = str(value).strip().lower()
    if text in {"false", "0", "no", "n", "nao", "não", "f"}:
        return False
    if text in {"true", "1", "yes", "y", "sim", "t"}:
        return True
    return True


def _document_title_and_body(row: dict[str, Any]) -> tuple[str, str]:
    csv_row = _lookup_csv_row(
        campaign_id="sabesp_expansao_2026",
        run_id=str(row.get("run_id") or ""),
        source=str(row.get("source") or ""),
        record_id=str(row.get("id") or ""),
    )
    titulo = str(
        row.get("titulo")
        or row.get("title")
        or (csv_row or {}).get("titulo")
        or (csv_row or {}).get("title")
        or ""
    ).strip()
    body = str(
        (csv_row or {}).get("noticia")
        or row.get("noticia")
        or row.get("body")
        or ""
    ).strip()
    return titulo, body


def _reference_block(row: dict[str, Any], *, titulo: str, body: str) -> dict[str, Any]:
    url = str(row.get("url") or row.get("original_url") or "").strip() or None
    snapshot = row.get("snapshot_reference") or row.get("snapshot_path")
    pub = row.get("publication_date") or row.get("csv_data") or row.get("data")
    ref_status = "available" if url else "url_missing"
    if not url and not snapshot:
        ref_status = "original_reference_unverified"
    return {
        "original_url": url,
        "canonical_url": url,
        "historical_run_id": str(row.get("run_id") or "") or None,
        "snapshot_reference": snapshot,
        "snapshot_media_type": row.get("snapshot_media_type"),
        "publication_date": pub,
        "extracted_title": titulo,
        "extracted_body": body,
        "extracted_text_hash": frozen_text_sha256(titulo, body) if (titulo or body) else None,
        "reference_status": ref_status,
    }


def _frozen_display_text(titulo: str, body: str) -> str:
    if titulo and body:
        return f"{titulo}\n\n{body}"
    return titulo or body


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    items: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        items.append(json.loads(line))
    return items


def _atomic_write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent)
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
    finally:
        if tmp_path.is_file():
            tmp_path.unlink(missing_ok=True)


def _responses_path_for(instrument_path: Path) -> Path:
    return instrument_path.parent / instrument_path.name.replace(
        "_instrument_", "_responses_"
    )


def _item_has_embedded_responses(item: dict[str, Any]) -> bool:
    if any(
        item.get(field) not in (None, "")
        for field in BENCHMARK_EDITORIAL_FIELDS
    ):
        return True
    return bool(item.get("responses"))


def _build_instrument_item(
    *,
    row: dict[str, Any],
    task_id: str,
    benchmark_set: str,
    source: str,
    frozen: bool | None = None,
    independence_proven: bool | None = None,
) -> dict[str, Any]:
    titulo, body = _document_title_and_body(row)
    frozen_text = _frozen_display_text(titulo, body)
    doc_hash = frozen_text_sha256(titulo, body) if (titulo or body) else None
    item: dict[str, Any] = {
        "task_id": task_id,
        "document_id": str(row.get("id") or ""),
        "source": source,
        "benchmark_set": benchmark_set,
        "title": titulo[:240],
        "frozen_review_text_sha256": doc_hash,
        "protocol": "benchmark_human_review_protocol_v1",
        "instrument": "benchmark_human_instrument_b58execution_v1",
        "human_review_required": True,
        "frozen_review_text": frozen_text,
        "response_field_names": sorted(BENCHMARK_EDITORIAL_FIELDS),
        **_reference_block(row, titulo=titulo, body=body),
    }
    if frozen is not None:
        item["frozen"] = frozen
    if independence_proven is not None:
        item["independence_proven"] = independence_proven
    return item


def validate_pertinence_fillable_instrument(
    *,
    instrument_jsonl: Path,
    split_path: Path | None = None,
    expected_count: int = 202,
) -> dict[str, Any]:
    """Valida instrumento preenchível (fail-closed)."""
    errors: list[str] = []
    warnings: list[str] = []
    if not instrument_jsonl.is_file():
        return {
            "ok": False,
            "instrument_exists": False,
            "errors": [f"instrumento ausente: {instrument_jsonl}"],
        }
    items: list[dict[str, Any]] = []
    for line_no, line in enumerate(
        instrument_jsonl.read_text(encoding="utf-8").splitlines(), start=1
    ):
        line = line.strip()
        if not line:
            continue
        try:
            items.append(json.loads(line))
        except json.JSONDecodeError:
            errors.append(f"linha {line_no}: JSON inválido")
    ids = [str(i.get("document_id")) for i in items if i.get("document_id")]
    if len(ids) != len(items):
        errors.append("document_id ausente em uma ou mais linhas")
    dupes = {x for x in ids if ids.count(x) > 1}
    if dupes:
        errors.append(f"IDs duplicados: {sorted(dupes)[:5]}")
    missing_text = sum(1 for i in items if not str(i.get("frozen_review_text") or "").strip())
    if missing_text:
        errors.append(f"texto congelado ausente em {missing_text} itens")
    missing_fields = sum(
        1 for i in items if "human_review_required" not in i or "review_item_id" not in i
    )
    if missing_fields:
        errors.append(f"campos obrigatórios ausentes em {missing_fields} itens")
    hash_mismatch = 0
    for item in items:
        titulo = str(item.get("extracted_title") or item.get("title") or "")
        body = str(item.get("extracted_body") or "")
        if not body and item.get("frozen_review_text"):
            ft = str(item["frozen_review_text"])
            if "\n\n" in ft:
                titulo, _, body = ft.partition("\n\n")
            else:
                body = ft
        expected = frozen_text_sha256(titulo, body) if (titulo or body) else None
        recorded = item.get("frozen_review_text_sha256")
        if expected and recorded and expected != recorded:
            hash_mismatch += 1
    if hash_mismatch:
        errors.append(f"hash documental divergente em {hash_mismatch} itens")
    ledger_equal = None
    if split_path is None:
        warnings.append("split ausente: integridade de IDs não verificada")
        ledger_equal = False
    elif not split_path.is_file():
        errors.append(f"split autorizado ausente: {split_path}")
        ledger_equal = False
    else:
        split = json.loads(split_path.read_text(encoding="utf-8"))
        expected_sha = split.get("private_id_set_sha256") or split.get("ledger_id_set_sha256")
        actual_sha = _sha_ids(ids)
        ledger_equal = expected_sha == actual_sha
        if not ledger_equal:
            errors.append("id_set_sha256 diverge do split L2")
    if len(items) != expected_count:
        errors.append(f"count={len(items)} esperado {expected_count}")
    ok = not errors and ledger_equal is not False
    return {
        "ok": ok,
        "instrument_exists": True,
        "instrument_readable": True,
        "instrument_path": str(instrument_jsonl),
        "count": len(items),
        "expected_count": expected_count,
        "instrument_unique_ids": len(set(ids)) == len(ids),
        "ledger_ids_equal_instrument_ids": ledger_equal,
        "documents_accessible": missing_text == 0,
        "evaluation_fields_available": missing_fields == 0,
        "missing_frozen_text_count": missing_text,
        "document_hash_mismatch_count": hash_mismatch,
        "errors": errors,
        "warnings": warnings,
        "id_set_sha256": _sha_ids(ids),
    }


def import_pertinence_review_responses(
    rows: list[dict[str, Any]],
    *,
    instrument_jsonl: Path,
    protocol: str = "pertinence_human_review_instrument_v1",
    expected_documents: int = 202,
) -> dict[str, Any]:
    """Valida respostas contra IDs do instrumento autorizado."""
    index: dict[str, dict[str, Any]] = {}
    for line in instrument_jsonl.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        item = json.loads(line)
        doc_id = str(item.get("document_id") or "")
        if doc_id:
            index[doc_id] = item
    validated: list[dict[str, Any]] = []
    errors: list[str] = []
    seen: set[str] = set()
    for i, row in enumerate(rows):
        doc_id = str(row.get("document_id") or row.get("id") or "").strip()
        if not doc_id:
            errors.append(f"linha {i}: document_id ausente")
            continue
        if doc_id in seen:
            errors.append(f"{doc_id}: duplicado")
            continue
        seen.add(doc_id)
        if doc_id not in index:
            errors.append(f"{doc_id}: ID inexistente no instrumento")
            continue
        decision = row.get("review_decision") or row.get("decision")
        abstain = _parse_abstention_flag(row.get("abstention"))
        if decision == "abstain":
            abstain = True
        if abstain and decision not in (None, "abstain"):
            errors.append(f"{doc_id}: abstention inconsistente com review_decision")
        if abstain:
            state = "abstained"
        elif decision in PERTINENCE_DECISION_VALUES:
            state = "complete" if decision != "review_required" else "review_required"
        elif decision is None:
            state = "incomplete"
            errors.append(f"{doc_id}: review_decision ausente")
        else:
            state = "rejected"
            errors.append(f"{doc_id}: review_decision fora do domínio")
        if row.get("protocol") and row.get("protocol") != protocol:
            errors.append(f"{doc_id}: protocol incompatível")
        validated.append(
            {
                "document_id": doc_id,
                "review_item_id": index[doc_id].get("review_item_id"),
                "state": state,
                "review_decision": decision,
                "abstention": abstain,
                "reason_code": row.get("reason_code"),
                "justification": row.get("justification"),
            }
        )
    completed = [
        r
        for r in validated
        if r["state"] in {"complete", "abstained"}
        and r["state"] != "review_required"
    ]
    review_required = [r for r in validated if r["state"] == "review_required"]
    abstained = [r for r in validated if r["state"] == "abstained"]
    missing = sorted(set(index) - {r["document_id"] for r in validated})
    import_integrity_ok = not errors
    human_review_complete = (
        import_integrity_ok
        and len(validated) == expected_documents
        and not missing
        and all(r["state"] in {"complete", "abstained"} for r in validated)
    )
    return {
        "schema_version": "pertinence_human_import_v2",
        "protocol": protocol,
        "import_integrity_ok": import_integrity_ok,
        "ok": import_integrity_ok,
        "expected_documents": expected_documents,
        "received_documents": len(rows),
        "valid_documents": len(validated),
        "completed_documents": len(completed),
        "abstained_documents": len(abstained),
        "review_required_documents": len(review_required),
        "missing_documents": missing,
        "invalid_documents": len(errors),
        "human_review_complete": human_review_complete,
        "scientific_reference_ready": human_review_complete,
        "n_validated": len(validated),
        "n_errors": len(errors),
        "errors": errors,
        "records": validated,
    }


def build_per_source_development_selection(
    inventory: dict[str, Any],
    *,
    stamp: str,
    dev_target: int = 30,
) -> dict[str, Any]:
    """Seleção determinística de desenvolvimento por fonte (metadados, sem texto)."""
    by_source: dict[str, list[dict[str, Any]]] = {}
    for row in inventory.get("development") or []:
        src = str(row.get("source") or "")
        by_source.setdefault(src, []).append(row)
    sources_out: list[dict[str, Any]] = []
    for key in MANDATORY_FOURTEEN:
        rows = by_source.get(key, [])
        available = len({str(r.get("id")) for r in rows if r.get("id")})
        n_select = min(dev_target, available)
        seed = f"b58_ready_dev_{stamp}_{key}"
        selected_ids = _select_document_ids(rows, n_target=n_select, seed=seed) if rows else []
        fingerprint = hashlib.sha256(
            json.dumps({"seed": seed, "ids": selected_ids}, sort_keys=True).encode()
        ).hexdigest()
        sources_out.append(
            {
                "source": key,
                "available_unique_documents": available,
                "selected_development_documents": len(selected_ids),
                "selection_method": "deterministic_sha256_rank",
                "selection_seed": seed,
                "selection_fingerprint": fingerprint,
                "selected_document_ids": selected_ids,
                "human_instrument_ready": available > 0,
                "remaining_limitations": (
                    None
                    if available >= dev_target
                    else f"disponível {available} < alvo {dev_target}"
                ),
            }
        )
    return {
        "schema_version": "benchmark_dev_selection_manifest_v1",
        "wave": "B58-READY",
        "stamp": stamp,
        "inventory_reference": "docs/research_trail/benchmark_inventory_individual_b58_20261213_030404.json",
        "dev_target_per_source": dev_target,
        "mandatory_source_count": 14,
        "sources": sources_out,
    }


def _materialize_source_instrument(
    *,
    path: Path,
    ids: list[str],
    index_by_id: dict[str, dict[str, Any]],
    source: str,
    benchmark_set: str,
    task_prefix: str,
    frozen: bool | None = None,
    independence_proven: bool | None = None,
    force: bool = False,
) -> dict[str, Any]:
    existing = _read_jsonl(path)
    embedded_responses = any(_item_has_embedded_responses(i) for i in existing)
    responses_sidecar = _responses_path_for(path)
    if responses_sidecar.is_file() and _read_jsonl(responses_sidecar):
        embedded_responses = True
    if existing and embedded_responses and not force:
        return {
            "source": source,
            "benchmark_set": benchmark_set,
            "action": "preserved_responses",
            "instrument_path": str(path),
            "responses_path": str(responses_sidecar) if responses_sidecar.is_file() else None,
            "count": len(existing),
        }
    existing_by_id = {str(i.get("document_id")): i for i in existing if i.get("document_id")}
    lines: list[str] = []
    missing_ids: list[str] = []
    for idx, doc_id in enumerate(ids, start=1):
        row = index_by_id.get(str(doc_id))
        if not row:
            missing_ids.append(str(doc_id))
            continue
        new_item = _build_instrument_item(
            row=row,
            task_id=f"{task_prefix}-{source}-{idx:04d}",
            benchmark_set=benchmark_set,
            source=source,
            frozen=frozen,
            independence_proven=independence_proven,
        )
        old_item = existing_by_id.get(str(doc_id))
        if old_item and not force:
            old_hash = old_item.get("frozen_review_text_sha256")
            new_hash = new_item.get("frozen_review_text_sha256")
            if old_hash and new_hash and old_hash != new_hash and embedded_responses:
                raise RuntimeError(
                    f"{doc_id}: hash divergente com respostas existentes — bloqueado"
                )
            if old_hash == new_hash:
                lines.append(json.dumps(old_item, ensure_ascii=False))
                continue
        lines.append(json.dumps(new_item, ensure_ascii=False))
    if missing_ids:
        raise RuntimeError(f"{source}: IDs ausentes no inventário: {missing_ids[:5]}")
    new_parsed = [json.loads(x) for x in lines]
    if not existing:
        action = "created"
    elif new_parsed == existing:
        action = "reused_identical"
    else:
        action = "updated"
    if action not in {"reused_identical", "preserved_responses"}:
        payload = "\n".join(lines) + ("\n" if lines else "")
        _atomic_write_text(path, payload)
    validation = validate_materialized_instrument_file(
        path=path, selected_ids=ids, source=source
    )
    return {
        "source": source,
        "benchmark_set": benchmark_set,
        "action": action,
        "instrument_path": str(path),
        "responses_path": str(responses_sidecar),
        "count": validation.get("materialized_rows"),
        "validation": validation,
        "pointer_only_in_git": True,
    }


def validate_materialized_instrument_file(
    *,
    path: Path,
    selected_ids: list[str],
    source: str,
) -> dict[str, Any]:
    items = _read_jsonl(path)
    materialized_ids = [str(i.get("document_id")) for i in items if i.get("document_id")]
    selected = [str(x) for x in selected_ids]
    missing = sorted(set(selected) - set(materialized_ids))
    unexpected = sorted(set(materialized_ids) - set(selected))
    empty_titles = sum(1 for i in items if not str(i.get("title") or "").strip())
    empty_bodies = sum(
        1 for i in items if not str(i.get("extracted_body") or i.get("frozen_review_text") or "").strip()
    )
    hash_mismatches = 0
    source_mismatches = sum(1 for i in items if i.get("source") != source)
    for item in items:
        titulo = str(item.get("extracted_title") or item.get("title") or "")
        body = str(item.get("extracted_body") or "")
        if not body and item.get("frozen_review_text"):
            ft = str(item["frozen_review_text"])
            if "\n\n" in ft:
                titulo, _, body = ft.partition("\n\n")
            else:
                body = ft
        expected = frozen_text_sha256(titulo, body) if (titulo or body) else None
        recorded = item.get("frozen_review_text_sha256")
        if expected and recorded and expected != recorded:
            hash_mismatches += 1
    refs_ok = sum(1 for i in items if i.get("original_url"))
    return {
        "selected_ids": len(selected),
        "materialized_rows": len(items),
        "unique_ids": len(set(materialized_ids)),
        "missing_ids": missing,
        "unexpected_ids": unexpected,
        "empty_titles": empty_titles,
        "empty_bodies": empty_bodies,
        "body_hash_mismatches": hash_mismatches,
        "source_mismatches": source_mismatches,
        "references_with_url": refs_ok,
        "unavailable_original_references": len(items) - refs_ok,
        "human_instrument_ready": not missing and empty_bodies == 0 and hash_mismatches == 0,
    }


def materialize_benchmark_dev_instruments(
    inventory: dict[str, Any],
    selection: dict[str, Any],
    *,
    state_root: Path | None = None,
    force: bool = False,
) -> dict[str, Any]:
    """Instrumentos privados de desenvolvimento — rematerialização segura."""
    root = state_root or Path(
        os.environ.get("FSL_BENCHMARK_HUMAN_ROOT", str(_DEFAULT_BENCHMARK_ROOT))
    )
    root.mkdir(parents=True, exist_ok=True)
    index_by_id = {
        str(r.get("id")): r for r in (inventory.get("development") or []) if r.get("id")
    }
    instruments: list[dict[str, Any]] = []
    for block in selection.get("sources") or []:
        src = str(block.get("source") or "")
        ids = block.get("selected_document_ids") or []
        if not ids:
            continue
        path = root / f"benchmark_dev_instrument_{src}_b58ready.jsonl"
        instruments.append(
            _materialize_source_instrument(
                path=path,
                ids=ids,
                index_by_id=index_by_id,
                source=src,
                benchmark_set="development",
                task_prefix="DEV",
                force=force,
            )
        )
    manifest_path = root / "benchmark_dev_instruments_manifest_b58ready.json"
    total_selected = sum(len(b.get("selected_document_ids") or []) for b in selection.get("sources") or [])
    total_materialized = sum(int(i.get("count") or 0) for i in instruments)
    manifest = {
        "schema_version": "benchmark_dev_instruments_manifest_v2",
        "wave": "B58-EXECUTION-READY",
        "selected_total": total_selected,
        "materialized_total": total_materialized,
        "instruments": instruments,
    }
    _atomic_write_text(manifest_path, json.dumps(manifest, indent=2) + "\n")
    manifest["manifest_path"] = str(manifest_path)
    return manifest


def load_cvm_freeze_document_ids() -> list[str]:
    if not CVM_FREEZE_PATH.is_file():
        return []
    data = json.loads(CVM_FREEZE_PATH.read_text(encoding="utf-8"))
    out: list[str] = []
    for doc in data.get("documents") or []:
        doc_id = str(doc.get("id") or doc.get("document_id") or "").strip()
        if doc_id:
            out.append(doc_id)
    return out


def materialize_benchmark_acceptance_instruments(
    inventory: dict[str, Any],
    *,
    state_root: Path | None = None,
    force: bool = False,
) -> dict[str, Any]:
    """Instrumentos CVM (30 congelados) e Exame (53 retrospectivos)."""
    root = state_root or Path(
        os.environ.get("FSL_BENCHMARK_HUMAN_ROOT", str(_DEFAULT_BENCHMARK_ROOT))
    )
    root.mkdir(parents=True, exist_ok=True)
    all_rows = list(inventory.get("development") or []) + list(
        inventory.get("acceptance_candidates") or []
    )
    index_by_id = {str(r.get("id")): r for r in all_rows if r.get("id")}
    cvm_ids = load_cvm_freeze_document_ids()
    exame_ids = sorted(
        {
            str(r.get("id"))
            for r in (inventory.get("acceptance_candidates") or [])
            if r.get("source") == "exame"
            and r.get("exposure") == "retrospective_validation"
            and r.get("id")
        }
    )
    instruments: list[dict[str, Any]] = []
    if cvm_ids:
        cvm_path = root / "benchmark_acceptance_frozen_instrument_cvm_ipe_b58ready.jsonl"
        instruments.append(
            _materialize_source_instrument(
                path=cvm_path,
                ids=cvm_ids,
                index_by_id=index_by_id,
                source="cvm_ipe",
                benchmark_set="acceptance_frozen",
                task_prefix="ACC-CVM",
                frozen=True,
                independence_proven=False,
                force=force,
            )
        )
    if exame_ids:
        ex_path = root / "benchmark_retrospective_instrument_exame_b58ready.jsonl"
        instruments.append(
            _materialize_source_instrument(
                path=ex_path,
                ids=exame_ids,
                index_by_id=index_by_id,
                source="exame",
                benchmark_set="retrospective_validation",
                task_prefix="RET-EXAME",
                frozen=False,
                independence_proven=False,
                force=force,
            )
        )
    manifest_path = root / "benchmark_acceptance_instruments_manifest_b58ready.json"
    manifest = {
        "schema_version": "benchmark_acceptance_instruments_manifest_v1",
        "wave": "B58-EXECUTION-READY",
        "cvm_expected": 30,
        "cvm_materialized": len(cvm_ids),
        "exame_expected": 53,
        "exame_materialized": len(exame_ids),
        "independence_proven_sets": 0,
        "instruments": instruments,
    }
    _atomic_write_text(manifest_path, json.dumps(manifest, indent=2) + "\n")
    manifest["manifest_path"] = str(manifest_path)
    return manifest


def import_benchmark_human_responses(
    rows: list[dict[str, Any]],
    *,
    instrument_jsonl: Path,
    expected_documents: int | None = None,
) -> dict[str, Any]:
    """Importa respostas editoriais P6 contra instrumento jsonl."""
    tasks = _read_jsonl(instrument_jsonl)
    index = {str(t.get("document_id") or t.get("task_id")): t for t in tasks}
    contract = TASK_CONTRACTS["editorial_standard"]
    validated: list[dict[str, Any]] = []
    errors: list[str] = []
    seen: set[str] = set()
    for i, row in enumerate(rows):
        doc_id = str(row.get("document_id") or row.get("task_id") or row.get("id") or "").strip()
        if not doc_id:
            errors.append(f"linha {i}: document_id ausente")
            continue
        if doc_id in seen:
            errors.append(f"{doc_id}: duplicado")
            continue
        seen.add(doc_id)
        task_def = index.get(doc_id)
        if not task_def:
            errors.append(f"{doc_id}: ausente no instrumento")
            continue
        inst_hash = task_def.get("frozen_review_text_sha256")
        if row.get("frozen_review_text_sha256") and row.get("frozen_review_text_sha256") != inst_hash:
            errors.append(f"{doc_id}: hash divergente do instrumento")
        edits = {
            k: row[k]
            for k in contract["allowed_fields"] | {"abstention"}
            if k in row
        }
        if _parse_abstention_flag(edits.get("abstention")):
            state = "abstained"
        else:
            state = completion_state(
                task_kind="editorial_standard",
                responses={k: str(v) for k, v in edits.items()},
                bind_state="exact_frozen_hash",
            )
        if state == "invalid":
            errors.append(f"{doc_id}: valor de resposta inválido")
        validated.append(
            {
                "document_id": doc_id,
                "task_id": task_def.get("task_id"),
                "source": task_def.get("source"),
                "benchmark_set": task_def.get("benchmark_set"),
                "state": state,
                "responses": edits,
            }
        )
    missing = sorted(set(index) - seen)
    expected = expected_documents if expected_documents is not None else len(tasks)
    complete = [r for r in validated if r["state"] == "complete"]
    abstained = [r for r in validated if r["state"] == "abstained"]
    import_integrity_ok = not errors
    human_review_complete = (
        import_integrity_ok
        and len(validated) == expected
        and not missing
        and all(r["state"] in {"complete", "abstained"} for r in validated)
    )
    return {
        "schema_version": "benchmark_human_import_v1",
        "instrument_path": str(instrument_jsonl),
        "import_integrity_ok": import_integrity_ok,
        "ok": import_integrity_ok,
        "expected_documents": expected,
        "received_documents": len(rows),
        "valid_documents": len(validated),
        "completed_documents": len(complete),
        "abstained_documents": len(abstained),
        "missing_documents": missing,
        "human_review_complete": human_review_complete,
        "metrics_evaluable": human_review_complete,
        "n_errors": len(errors),
        "errors": errors,
        "records": validated,
    }


def _pertinence_label_from_human(value: Any) -> bool | None:
    if value is None:
        return None
    text = str(value).strip().lower()
    if text in {"substantiva", "eligible", "sim", "yes", "positiva", "positive"}:
        return True
    if text in {"nao_substantiva", "not_eligible", "nao", "não", "no", "negativa", "negative"}:
        return False
    return None


def compute_benchmark_human_metrics(
    records: list[dict[str, Any]],
    *,
    automated_labels: dict[str, bool | None] | None = None,
) -> dict[str, Any]:
    """Métricas de pertinência a partir de referências humanas importadas."""
    tp = fp = fn = tn = 0
    abstained = 0
    not_evaluable = 0
    for row in records:
        state = row.get("state")
        if state == "abstained":
            abstained += 1
            continue
        responses = row.get("responses") or row
        human = _pertinence_label_from_human(responses.get("pertinence") or row.get("review_decision"))
        doc_id = str(row.get("document_id") or "")
        auto = (automated_labels or {}).get(doc_id)
        if human is None:
            not_evaluable += 1
            continue
        if auto is None:
            not_evaluable += 1
            continue
        if human and auto:
            tp += 1
        elif human and not auto:
            fp += 1
        elif not human and auto:
            fn += 1
        else:
            tn += 1
    denom_p = tp + fp
    denom_r = tp + fn
    precision = (tp / denom_p) if denom_p else None
    recall = (tp / denom_r) if denom_r else None
    f1 = None
    if precision is not None and recall is not None and (precision + recall):
        f1 = 2 * precision * recall / (precision + recall)
    if denom_p == 0 and denom_r == 0:
        precision = recall = f1 = "not_evaluable"
    return {
        "schema_version": "benchmark_human_metrics_v1",
        "pertinence_precision": precision,
        "pertinence_recall": recall,
        "pertinence_f1": f1,
        "counts": {"tp": tp, "fp": fp, "fn": fn, "tn": tn},
        "abstained": abstained,
        "not_evaluable": not_evaluable,
        "evaluated": tp + fp + fn + tn,
    }


def build_engineering_human_stage_readiness(
    *,
    stamp: str,
    pertinence_validation: dict[str, Any],
    dev_manifest: dict[str, Any] | None,
    acceptance_manifest: dict[str, Any] | None,
    dev_validation_ok: bool,
    acceptance_validation_ok: bool,
    import_p6_ready: bool,
    metrics_pipeline_ready: bool,
    supervisor_functional: bool | None = None,
    ocr_functional: bool = False,
) -> dict[str, Any]:
    pert_ok = bool(pertinence_validation.get("ok"))
    dev_instruments = (dev_manifest or {}).get("instruments") or []
    dev_materialized = int((dev_manifest or {}).get("materialized_total") or 0)
    dev_selected = int((dev_manifest or {}).get("selected_total") or 0)
    acc_inst = (acceptance_manifest or {}).get("instruments") or []
    p6_dev_ready = dev_validation_ok and dev_materialized == dev_selected and dev_selected > 0
    p6_acc_ready = acceptance_validation_ok and bool(acc_inst)
    global_ready = pert_ok and p6_dev_ready and import_p6_ready and metrics_pipeline_ready
    return {
        "schema_version": "engineering_human_stage_readiness_v2",
        "wave": "B58-EXECUTION-READY",
        "stamp": stamp,
        "engineering_ready_for_human_stage": global_ready,
        "engineering_ready_for_pertinence_review": pert_ok and import_p6_ready,
        "engineering_ready_for_p6_development": p6_dev_ready,
        "engineering_ready_for_available_acceptance_panels": p6_acc_ready,
        "human_validation_pending": True,
        "scientific_approval_pending": True,
        "future_temporal_completion_pending": True,
        "official_promotion": False,
        "full_plan_implementation_met": False,
        "pertinence": {
            "instrument_exists": pertinence_validation.get("instrument_exists"),
            "instrument_integrity_ok": pert_ok,
            "response_contract_ready": True,
            "import_ready": True,
            "ready": pert_ok,
        },
        "p6_development": {
            "mandatory_sources_represented": 14,
            "instruments_validated": dev_validation_ok,
            "selected_total": dev_selected,
            "materialized_total": dev_materialized,
            "response_contract_ready": True,
            "import_ready": import_p6_ready,
            "metrics_pipeline_ready": metrics_pipeline_ready,
            "ready": p6_dev_ready,
        },
        "p6_acceptance": {
            "existing_panels_preserved": True,
            "cvm_expected": (acceptance_manifest or {}).get("cvm_expected", 30),
            "cvm_materialized": (acceptance_manifest or {}).get("cvm_materialized"),
            "exame_expected": (acceptance_manifest or {}).get("exame_expected", 53),
            "exame_materialized": (acceptance_manifest or {}).get("exame_materialized"),
            "instruments_validated": acceptance_validation_ok,
            "independence_status": "not_proven",
            "import_ready": import_p6_ready,
            "metrics_pipeline_ready": metrics_pipeline_ready,
            "ready_for_available_panels": p6_acc_ready,
        },
        "operational_collection": {
            "supervisor_functional": supervisor_functional,
        },
        "temporal_completion": {
            "runbook_validated": True,
            "future_period_pending": True,
        },
        "ocr": {
            "functional": ocr_functional,
            "external_blocker": not ocr_functional,
        },
        "pertinence_instrument_ok": pert_ok,
        "development_instruments_private_manifest": (dev_manifest or {}).get("manifest_path"),
        "acceptance_instruments_private_manifest": (acceptance_manifest or {}).get(
            "manifest_path"
        ),
    }


def load_inventory(path: Path | None = None) -> dict[str, Any]:
    rel = path or (
        PROJECT_ROOT
        / "docs/research_trail/benchmark_inventory_individual_b58_20261213_030404.json"
    )
    return json.loads(rel.read_text(encoding="utf-8"))