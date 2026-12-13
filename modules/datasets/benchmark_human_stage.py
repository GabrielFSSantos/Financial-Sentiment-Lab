"""Preparação B58-READY: seleção P6, validação e importação de instrumentos humanos."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any

from modules.datasets.annotation_eligibility import frozen_text_sha256
from modules.datasets.scientific_corpus_views import _lookup_csv_row
from modules.scrapers import PROJECT_ROOT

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


def _body_for_row(row: dict[str, Any]) -> str:
    csv_row = _lookup_csv_row(
        campaign_id="sabesp_expansao_2026",
        run_id=str(row.get("run_id") or ""),
        source=str(row.get("source") or ""),
        record_id=str(row.get("id") or ""),
    )
    title = str(row.get("title") or "")
    body = str(
        (csv_row or {}).get("noticia")
        or row.get("noticia")
        or row.get("body")
        or ""
    )
    return f"{title}\n\n{body}".strip()


def validate_pertinence_fillable_instrument(
    *,
    instrument_jsonl: Path,
    split_path: Path | None = None,
    expected_count: int = 202,
) -> dict[str, Any]:
    """Valida instrumento preenchível (texto em path privado autorizado)."""
    errors: list[str] = []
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
    dupes = {x for x in ids if ids.count(x) > 1}
    if dupes:
        errors.append(f"IDs duplicados: {sorted(dupes)[:5]}")
    missing_text = sum(1 for i in items if not str(i.get("frozen_review_text") or "").strip())
    ledger_equal = None
    if split_path and split_path.is_file():
        split = json.loads(split_path.read_text(encoding="utf-8"))
        expected_sha = split.get("private_id_set_sha256") or split.get("ledger_id_set_sha256")
        actual_sha = _sha_ids(ids)
        ledger_equal = expected_sha == actual_sha
        if not ledger_equal:
            errors.append("id_set_sha256 diverge do split L2")
    if len(items) != expected_count:
        errors.append(f"count={len(items)} esperado {expected_count}")
    return {
        "ok": not errors,
        "instrument_exists": True,
        "instrument_readable": True,
        "instrument_path": str(instrument_jsonl),
        "count": len(items),
        "expected_count": expected_count,
        "instrument_unique_ids": len(set(ids)) == len(ids),
        "ledger_ids_equal_instrument_ids": ledger_equal,
        "documents_accessible": missing_text == 0,
        "evaluation_fields_available": all(
            "human_review_required" in i for i in items
        ),
        "missing_frozen_text_count": missing_text,
        "errors": errors,
        "id_set_sha256": _sha_ids(ids),
    }


def import_pertinence_review_responses(
    rows: list[dict[str, Any]],
    *,
    instrument_jsonl: Path,
    protocol: str = "pertinence_human_review_instrument_v1",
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
        abstain = bool(row.get("abstention"))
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
    return {
        "schema_version": "pertinence_human_import_v1",
        "protocol": protocol,
        "n_validated": len(validated),
        "n_errors": len(errors),
        "errors": errors,
        "records": validated,
        "ok": not errors,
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


def materialize_benchmark_dev_instruments(
    inventory: dict[str, Any],
    selection: dict[str, Any],
    *,
    state_root: Path | None = None,
) -> dict[str, Any]:
    """Instrumentos preenchíveis privados (jsonl) por fonte com corpo congelado."""
    root = state_root or Path(
        os.environ.get("FSL_BENCHMARK_HUMAN_ROOT", str(_DEFAULT_BENCHMARK_ROOT))
    )
    root.mkdir(parents=True, exist_ok=True)
    index_by_id = {str(r.get("id")): r for r in (inventory.get("development") or []) if r.get("id")}
    instruments: list[dict[str, Any]] = []
    for block in selection.get("sources") or []:
        src = str(block.get("source") or "")
        ids = block.get("selected_document_ids") or []
        if not ids:
            continue
        path = root / f"benchmark_dev_instrument_{src}_b58ready.jsonl"
        with path.open("w", encoding="utf-8") as handle:
            for idx, doc_id in enumerate(ids, start=1):
                row = index_by_id.get(str(doc_id))
                if not row:
                    continue
                frozen = _body_for_row(row)
                item = {
                    "task_id": f"DEV-{src}-{idx:04d}",
                    "document_id": doc_id,
                    "source": src,
                    "benchmark_set": "development",
                    "title": str(row.get("title") or "")[:240],
                    "frozen_review_text_sha256": frozen_text_sha256(
                        str(row.get("title") or ""), frozen.split("\n\n", 1)[-1] if frozen else ""
                    )
                    if frozen
                    else None,
                    "protocol": "benchmark_human_review_protocol_v1",
                    "instrument": "benchmark_dev_instrument_b58ready_v1",
                    "human_review_required": True,
                    "frozen_review_text": frozen,
                }
                handle.write(json.dumps(item, ensure_ascii=False) + "\n")
        instruments.append(
            {
                "source": src,
                "count": len(ids),
                "instrument_path": str(path),
                "pointer_only_in_git": True,
            }
        )
    manifest_path = root / "benchmark_dev_instruments_manifest_b58ready.json"
    manifest = {
        "schema_version": "benchmark_dev_instruments_manifest_v1",
        "wave": "B58-READY",
        "instruments": instruments,
    }
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    manifest["manifest_path"] = str(manifest_path)
    return manifest


def load_inventory(path: Path | None = None) -> dict[str, Any]:
    rel = path or (
        PROJECT_ROOT
        / "docs/research_trail/benchmark_inventory_individual_b58_20261213_030404.json"
    )
    return json.loads(rel.read_text(encoding="utf-8"))