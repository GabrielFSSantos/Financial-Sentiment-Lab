"""Inventário exclusivo da rodada ``full_recollection_b11`` (manifesto + CSV auditado)."""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any, Mapping
from zoneinfo import ZoneInfo

from modules.scrapers import PROJECT_ROOT
from modules.scrapers.benchmark.cvm_sidecar_evidence import (
    link_csv_row_to_sidecar,
    load_cvm_sidecar_index,
    load_regulator_sidecar_index,
    structural_status_from_regulator_sidecar,
    structural_status_from_sidecar,
    text_sha256_from_body,
)
from modules.scrapers.campaign.csv_run_audit import audit_csv_file, resolve_run_csv
from modules.scrapers.campaign.loader import read_run_manifest
from modules.scrapers.campaign.target_pertinence import classify_campaign_row
from modules.datasets.p8_journalistic_evidence import structural_status_for_journalistic_row
from modules.datasets.p8_ri_evidence import (
    link_ri_csv_row,
    load_ri_sidecar_index,
    structural_status_from_ri_meta,
)
from modules.scrapers.schema.csv import dedupe_key, read_csv, url_identity_key

_TZ = ZoneInfo("America/Sao_Paulo")
_CAMPAIGN = "sabesp_expansao_2026"
_COLLECTION_ROUND = "full_recollection_b11"
_INVENTORY_RULES_VERSION = "recollection_inventory_b37_20261210"

_SUCCESSOR_RE = re.compile(r"_succ_(b\d+)_(\d{8})$")
_INSTITUTIONAL_SOURCES = frozenset({"sabesp_ri", "cvm_ipe"})
_REGULATORY_INSTITUTIONAL_SOURCES = frozenset({"arsesp", "cetesb", "mp_sp"})
_CMS_PORTAL_SOURCES = frozenset({"sabesp_noticias"})
_PROVEN_STRUCTURAL = frozenset(
    {
        "journalistic_window_evidence_ok",
        "institutional_ri_document_complete",
        "institutional_regulator_document_complete",
        "institutional_regulator_html_complete",
        "pdf_complete_sidecar",
    }
)


def campaign_source_keys() -> tuple[str, ...]:
    import yaml

    path = PROJECT_ROOT / "configs/campaigns/sabesp_expansao_2026/campaign.yaml"
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    return tuple(str(s) for s in (raw.get("sites") or []))


@dataclass(frozen=True)
class RunLineage:
    run_id: str
    job_id: str | None
    source: str | None
    campaign_revision: str | None
    manifest_path: str
    is_running_backlog: bool = False


@dataclass
class _SourceUniverse:
    occurrences: int = 0
    record_ids: set[str] = field(default_factory=set)
    dedupe_keys: set[str] = field(default_factory=set)
    url_keys: set[str] = field(default_factory=set)
    text_shas: set[str] = field(default_factory=set)
    structural_basic_ok: int = 0
    integrity_proven: int = 0
    eligible_target: int = 0
    pertinence_review: int = 0
    exclude_other_entity: int = 0
    exclude_incidental: int = 0
    quarantine_documental: int = 0
    jobs_audited: int = 0


def _parse_row_date(raw: str) -> date | None:
    text = (raw or "").strip()[:10]
    if len(text) < 10:
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def _successor_rank(run_id: str) -> tuple[int, str]:
    """Ordena runs sucessores pelo número da onda em ``_succ_b{N}_YYYYMMDD``."""
    m = _SUCCESSOR_RE.search(run_id)
    if m:
        wave = m.group(1).lower()
        stamp = m.group(2)
        wave_num = 0
        if wave.startswith("b") and wave[1:].isdigit():
            wave_num = int(wave[1:])
        return (wave_num, stamp)
    return (0, run_id)


_TERMINAL_MERGE_RANK: dict[str, int] = {
    "eligible_proven": 90,
    "eligible_basic_unproven": 70,
    "structural_review_extraction": 45,
    "structural_review_evidence": 40,
    "structural_review_title_only": 35,
    "pertinence_review": 25,
    "quarantine_documental": 15,
    "exclude_other_entity": 8,
    "exclude_incidental": 8,
    "exclude_pertinence": 8,
    "document_invalid_empty": 0,
}


def _document_merge_precedence(entry: Mapping[str, Any]) -> tuple[int, int, tuple[int, str]]:
    """Precedência de merge: qualidade estrutural > onda sucessora."""
    terminal = str(entry.get("terminal_disposition") or "")
    term_rank = _TERMINAL_MERGE_RANK.get(terminal, 20)
    proven = str(entry.get("integrity_proven") or "")
    basic = str(entry.get("integrity_basic") or "")
    proven_rank = 35 if proven in _PROVEN_STRUCTURAL else 0
    if basic == "structurally_ok" and proven_rank == 0:
        proven_rank = 18
    if any(
        token in proven
        for token in ("partial", "incomplete", "unverified", "review", "unknown", "missing")
    ):
        proven_rank = min(proven_rank, 12)
    run_rank = entry.get("_run_rank")
    if not isinstance(run_rank, tuple):
        run_rank = _successor_rank(str(entry.get("run_id") or ""))
    return (term_rank, proven_rank, run_rank)


def job_has_stable_attempt_artifacts(job: Mapping[str, Any]) -> bool:
    """Tentativa encerrada com artefatos consistentes — mesmo job ainda ``queued``."""
    if int(job.get("attempts") or 0) < 1:
        return False
    run_id = str(job.get("run_id") or "").strip()
    source = str(job.get("source") or "").strip()
    job_id = str(job.get("job_id") or "").strip()
    if not run_id or not source:
        return False
    manifest_path = (
        PROJECT_ROOT
        / f"data/campaigns/{_CAMPAIGN}/scrapers/runs/{run_id}/run_manifest.json"
    )
    summary_path = PROJECT_ROOT / f"outputs/campaigns/{_CAMPAIGN}/scrape/{run_id}/matrix_summary.json"
    if not manifest_path.is_file() or not summary_path.is_file():
        return False
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return False
    if str(manifest.get("run_id") or "").strip() != run_id:
        return False
    if str(manifest.get("campaign_id") or "") not in {"", _CAMPAIGN}:
        return False
    backlog_mid = str(manifest.get("backlog_job_id") or "").strip()
    if job_id and backlog_mid and backlog_mid != job_id:
        return False
    try:
        summary = json.loads(summary_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return False
    if not isinstance(summary.get("entries"), list):
        return False
    hist = job.get("attempt_history") or []
    if hist and str(hist[-1].get("phase") or "") not in {"", "finished"}:
        return False
    csv_path = resolve_run_csv(campaign_id=_CAMPAIGN, run_id=run_id, source=source)
    if not csv_path.is_file():
        return False
    audit = audit_csv_file(csv_path)
    if audit.get("error"):
        return False
    return True


def _job_for_inventory_views(job: Mapping[str, Any], *, running_overlay: bool) -> dict[str, Any]:
    if not running_overlay:
        return dict(job)
    patched = dict(job)
    patched["execution_state"] = "exited"
    return patched


def job_in_inventory_view(
    job: dict[str, Any],
    view: str,
    *,
    stable_queued: bool = False,
    complementary_only: bool = False,
) -> bool:
    """``audited``/``candidate``: jobs ``exited``; ``operational``: cobertura terminal."""
    state = str(job.get("execution_state") or "")
    stable = stable_queued and state == "queued" and job_has_stable_attempt_artifacts(job)
    if view in {"candidate", "audited"}:
        if stable or complementary_only:
            return True
        return state == "exited"
    if view == "operational":
        if state != "exited":
            return False
        cov = str(job.get("coverage_state") or "")
        disp = str(job.get("operational_disposition") or "")
        if cov == "complete_for_defined_routes":
            return True
        return disp == "terminal_for_current_scope"
    return state == "exited"


def _load_backlog_jobs(backlog_path: Path | None) -> dict[str, dict[str, Any]]:
    if not backlog_path or not backlog_path.is_file():
        return {}
    data = json.loads(backlog_path.read_text(encoding="utf-8"))
    out: dict[str, dict[str, Any]] = {}
    for job in data.get("jobs") or []:
        if not isinstance(job, dict):
            continue
        jid = str(job.get("job_id") or "").strip()
        if jid:
            out[jid] = job
    return out


def iter_manifest_runs(
    *,
    collection_round: str = _COLLECTION_ROUND,
) -> list[RunLineage]:
    runs_root = PROJECT_ROOT / f"data/campaigns/{_CAMPAIGN}/scrapers/runs"
    rows: list[RunLineage] = []
    if not runs_root.is_dir():
        return rows
    for run_dir in sorted(runs_root.iterdir()):
        if not run_dir.is_dir():
            continue
        manifest = read_run_manifest(run_dir)
        if not manifest or manifest.get("collection_round") != collection_round:
            continue
        planned = manifest.get("planned_sites") or []
        src = str(manifest.get("source") or "").strip() or (
            str(planned[0]).strip() if planned else ""
        )
        rows.append(
            RunLineage(
                run_id=run_dir.name,
                job_id=str(manifest.get("backlog_job_id") or "") or None,
                source=src or None,
                campaign_revision=str(manifest.get("campaign_revision") or "") or None,
                manifest_path=(run_dir / "run_manifest.json").relative_to(PROJECT_ROOT).as_posix(),
            )
        )
    return rows


def _csv_row_by_record_id(
    *,
    run_id: str,
    source: str,
    record_id: str,
) -> dict[str, str] | None:
    path = resolve_run_csv(campaign_id=_CAMPAIGN, run_id=run_id, source=source)
    if not path.is_file():
        return None
    try:
        rows = read_csv(path)
    except OSError:
        return None
    target = str(record_id or "").strip()
    for row in rows:
        if str(row.get("id") or "").strip() == target:
            return row
    return None


def _complementary_run_contributes_to_job(
    run_id: str,
    *,
    source: str,
    job_since: str,
    job_until: str,
) -> bool:
    path = resolve_run_csv(campaign_id=_CAMPAIGN, run_id=run_id, source=source)
    if not path.is_file():
        return False
    try:
        rows = read_csv(path)
    except OSError:
        return False
    for row in rows:
        in_win, _ = _row_in_window(
            row, job_since, job_until, allow_missing_date=False
        )
        if in_win:
            return True
    return False


def _lineage_runs_for_job(
    job: dict[str, Any],
    lineage: list[RunLineage],
    *,
    manifest_run_ids: set[str],
) -> list[str]:
    """Runs elegíveis: mesmo job_id indexado; predecessores declarados com manifesto válido."""
    jid = str(job.get("job_id") or "")
    source = str(job.get("source") or "")
    preferred = str(job.get("run_id") or "").strip()
    ids: set[str] = set()
    job_since = str(job.get("since") or "")[:10]
    job_until = str(job.get("until") or "")[:10]
    for row in lineage:
        if row.source and row.source != source:
            continue
        # Sem backlog_job_id explícito: não herdar run da mesma fonte para todos os jobs.
        if not row.job_id or row.job_id != jid:
            continue
        if row.run_id in manifest_run_ids:
            ids.add(row.run_id)
    for row in lineage:
        if row.source and row.source != source:
            continue
        if row.run_id not in manifest_run_ids:
            continue
        run_dir = PROJECT_ROOT / f"data/campaigns/{_CAMPAIGN}/scrapers/runs/{row.run_id}"
        manifest = read_run_manifest(run_dir) or {}
        if str(manifest.get("run_purpose") or "") != "complementary_discovery":
            continue
        if not (job_since and job_until):
            continue
        # Run complementar multitrimestre: atribuição por data pública no CSV, não só backlog_job_id.
        if _complementary_run_contributes_to_job(
            row.run_id, source=source, job_since=job_since, job_until=job_until
        ):
            ids.add(row.run_id)
    for link in job.get("run_lineage") or []:
        if not isinstance(link, dict):
            continue
        for key in ("predecessor_run_id", "successor_run_id"):
            rid = str(link.get(key) or "").strip()
            if rid and rid in manifest_run_ids:
                ids.add(rid)
    if preferred and preferred in manifest_run_ids:
        ids.add(preferred)
    return sorted(ids, key=lambda r: (_successor_rank(r), r))


def _canonical_run_for_job(
    job: dict[str, Any],
    lineage: list[RunLineage],
    *,
    eligible_run_ids: list[str],
) -> str | None:
    preferred = str(job.get("run_id") or "").strip()
    if preferred and preferred in eligible_run_ids:
        return preferred
    return None


def _row_integrity_basic(row: dict[str, str]) -> str:
    body = (row.get("noticia") or "").strip()
    title = (row.get("titulo") or "").strip()
    if not body:
        return "empty_body"
    if title and body == title:
        return "title_only"
    if len(body) < 40 and not re.search(r"\b(sabesp|sbsp3)\b", body, re.I):
        return "suspicious_short"
    return "structurally_ok"


def _row_integrity_proven_regulator(
    *,
    run_id: str,
    row: dict[str, str],
    regulator_index: dict[str, list[dict[str, Any]]],
) -> tuple[str, str | None]:
    body = str(row.get("noticia") or "").strip()
    rid = str(row.get("id") or "").strip()
    if not body:
        return "empty_body", None
    body_sha = text_sha256_from_body(body) if body else None
    meta, link = link_csv_row_to_sidecar(
        record_id=rid,
        run_id=run_id,
        sidecar_index=regulator_index,
        body_text_sha256=body_sha,
    )
    status = structural_status_from_regulator_sidecar(meta)
    if meta is not None:
        sidecar_path = str(meta.get("_sidecar_path") or "").strip()
        sidecar_run = str(meta.get("_sidecar_run_id") or "").strip()
        if sidecar_path:
            link = f"{link}|sidecar={sidecar_path}"
        if sidecar_run and sidecar_run != run_id:
            link = f"{link}|sidecar_run={sidecar_run}"
        return status, link
    if link == "sidecar_missing":
        return "institutional_regulator_unverified", link
    return status, link


def _row_integrity_proven(
    *,
    source: str,
    run_id: str,
    row: dict[str, str],
    ri_index: dict[str, dict[str, Any]],
    cvm_index: dict[str, list[dict[str, Any]]],
    regulator_index: dict[str, list[dict[str, Any]]],
    cms_portal_index: dict[str, list[dict[str, Any]]] | None = None,
) -> tuple[str, str | None]:
    if source in _REGULATORY_INSTITUTIONAL_SOURCES:
        return _row_integrity_proven_regulator(
            run_id=run_id,
            row=row,
            regulator_index=regulator_index,
        )
    if source in _CMS_PORTAL_SOURCES and cms_portal_index is not None:
        return _row_integrity_proven_regulator(
            run_id=run_id,
            row=row,
            regulator_index=cms_portal_index,
        )
    body = str(row.get("noticia") or "")
    rid = str(row.get("id") or "").strip()
    body_sha = text_sha256_from_body(body) if body.strip() else None
    if source == "sabesp_ri":
        meta, link = link_ri_csv_row(
            record_id=rid,
            run_id=run_id,
            sidecar_index=ri_index,
            body_text_sha256=body_sha,
        )
        return structural_status_from_ri_meta(meta), link
    if source == "cvm_ipe":
        meta, link = link_csv_row_to_sidecar(
            record_id=rid,
            run_id=run_id,
            sidecar_index=cvm_index,
            body_text_sha256=body_sha,
        )
        return structural_status_from_sidecar(meta), link
    structural, link = structural_status_for_journalistic_row(
        campaign_id=_CAMPAIGN,
        run_id=run_id,
        source=source,
        row_date_raw=str(row.get("data") or ""),
        body=body,
        record_id=rid or None,
        url=str(row.get("url") or "") or None,
    )
    return structural, link


def _classify_row(row: dict[str, str]) -> dict[str, str]:
    return classify_campaign_row(
        empresa=str(row.get("empresa") or ""),
        body=str(row.get("noticia") or ""),
        titulo=str(row.get("titulo") or ""),
    )


def terminal_disposition(
    *,
    integrity_basic: str,
    integrity_proven: str,
    pertinence: dict[str, str],
) -> str:
    disp = pertinence.get("pertinence_disposition") or ""
    bucket = pertinence.get("review_bucket") or ""
    if integrity_basic == "empty_body":
        return "document_invalid_empty"
    if integrity_basic == "title_only":
        return "structural_review_title_only"
    if "quarantine" in integrity_proven:
        return "quarantine_documental"
    if disp == "other_entity_primary":
        return "exclude_other_entity"
    if disp == "incidental_mention":
        return "exclude_incidental"
    if bucket == "pertinence_review":
        return "pertinence_review"
    if integrity_proven in _PROVEN_STRUCTURAL and bucket == "target_view_ok":
        return "eligible_proven"
    if integrity_basic == "structurally_ok" and bucket == "target_view_ok":
        return "eligible_basic_unproven"
    if integrity_proven not in _PROVEN_STRUCTURAL and integrity_basic == "structurally_ok":
        if "partial" in integrity_proven or "provisional" in integrity_proven:
            return "structural_review_extraction"
        if integrity_proven not in {"", "structurally_ok"}:
            return "structural_review_evidence"
    if bucket == "exclude_target_view":
        return "exclude_pertinence"
    return "pertinence_review"


def _row_in_window(
    row: dict[str, str], since: str, until: str, *, allow_missing_date: bool = True
) -> tuple[bool, str]:
    win0, win1 = _parse_row_date(since), _parse_row_date(until)
    raw = str(row.get("data") or "").strip()
    if not raw:
        return (True, "missing_date") if allow_missing_date else (False, "missing_date")
    d = _parse_row_date(raw)
    if d is None:
        return False, "invalid_date"
    if win0 and win1 and not (win0 <= d <= win1):
        return False, "out_of_window"
    return True, "in_window"


def _merge_job_documents(
    *,
    run_ids: list[str],
    source: str,
    since: str,
    until: str,
    ri_index: dict[str, dict[str, Any]],
    cvm_index: dict[str, list[dict[str, Any]]],
    regulator_index: dict[str, list[dict[str, Any]]],
    cms_portal_index: dict[str, list[dict[str, Any]]],
) -> dict[str, Any]:
    by_dedupe: dict[str, dict[str, Any]] = {}
    occurrences = 0
    skipped_window = 0
    for run_id in run_ids:
        path = resolve_run_csv(campaign_id=_CAMPAIGN, run_id=run_id, source=source)
        if not path.is_file():
            continue
        try:
            rows = read_csv(path)
        except OSError:
            continue
        for row in rows:
            in_win, win_flag = _row_in_window(row, since, until)
            if not in_win:
                if win_flag == "out_of_window":
                    skipped_window += 1
                continue
            occurrences += 1
            key = dedupe_key(row) or f"id:{row.get('id')}"
            basic = _row_integrity_basic(row)
            proven, proof_link = _row_integrity_proven(
                source=source,
                run_id=run_id,
                row=row,
                ri_index=ri_index,
                cvm_index=cvm_index,
                regulator_index=regulator_index,
                cms_portal_index=cms_portal_index,
            )
            pert = _classify_row(row)
            terminal = terminal_disposition(
                integrity_basic=basic,
                integrity_proven=proven,
                pertinence=pert,
            )
            rank = _successor_rank(run_id)
            entry = {
                "record_id": row.get("id"),
                "url": row.get("url"),
                "run_id": run_id,
                "window_flag": win_flag,
                "integrity_basic": basic,
                "integrity_proven": proven,
                "integrity_proof_link": proof_link,
                "pertinence": pert,
                "terminal_disposition": terminal,
                "_run_rank": rank,
            }
            prev = by_dedupe.get(key)
            new_prec = _document_merge_precedence(entry)
            if prev is None:
                by_dedupe[key] = entry
            else:
                prev_prec = _document_merge_precedence(prev)
                if new_prec > prev_prec:
                    by_dedupe[key] = entry
                elif new_prec == prev_prec and run_id != prev.get("run_id"):
                    entry["lineage_conflict"] = True
                    prev["lineage_conflict"] = True
    merged = []
    for item in by_dedupe.values():
        item.pop("_run_rank", None)
        merged.append(item)
    terminals = Counter(i["terminal_disposition"] for i in merged)
    basic_ctr = Counter(i["integrity_basic"] for i in merged)
    proven_ctr = Counter(i["integrity_proven"] for i in merged)
    return {
        "occurrences_all_runs": occurrences,
        "rows_skipped_out_of_window": skipped_window,
        "distinct_dedupe_keys": len(merged),
        "structurally_ok": basic_ctr.get("structurally_ok", 0),
        "integrity_proven_count": sum(1 for i in merged if i["integrity_proven"] in _PROVEN_STRUCTURAL),
        "pertinent_target_view": terminals.get("eligible_proven", 0) + terminals.get("eligible_basic_unproven", 0),
        "pertinent_proven_only": terminals.get("eligible_proven", 0),
        "pertinence_review": terminals.get("pertinence_review", 0)
        + terminals.get("structural_review_evidence", 0)
        + terminals.get("structural_review_extraction", 0)
        + terminals.get("structural_review_title_only", 0),
        "exclude_other_entity": terminals.get("exclude_other_entity", 0),
        "exclude_incidental": terminals.get("exclude_incidental", 0),
        "quarantine_documental": terminals.get("quarantine_documental", 0)
        + terminals.get("document_invalid_empty", 0),
        "terminal_disposition_counts": dict(terminals),
        "integrity_basic_counts": dict(basic_ctr),
        "integrity_proven_counts": dict(proven_ctr),
        "pertinence_counts": dict(Counter(i["pertinence"]["pertinence_disposition"] for i in merged)),
        "run_ids_merged": run_ids,
        "window_since": since,
        "window_until": until,
        "rules_version": _INVENTORY_RULES_VERSION,
        "reconciled_documents": merged,
    }


def _universe_to_source_row(u: _SourceUniverse, *, not_applicable: bool) -> dict[str, Any]:
    if not_applicable:
        return {
            "occurrences": 0,
            "distinct_ids": None,
            "distinct_urls": None,
            "distinct_texts": None,
            "distinct_dedupe_keys": None,
            "structurally_ok": 0,
            "integrity_proven": 0,
            "pertinent_sabesp": 0,
            "pertinence_review": 0,
            "exclude_other_entity": 0,
            "exclude_incidental": 0,
            "quarantine": 0,
            "jobs_audited": 0,
            "jobs_not_applicable": "não apurado",
        }
    return {
        "occurrences": u.occurrences,
        "distinct_ids": len(u.record_ids),
        "distinct_urls": len(u.url_keys),
        "distinct_texts": len(u.text_shas),
        "distinct_dedupe_keys": len(u.dedupe_keys),
        "structurally_ok": u.structural_basic_ok,
        "integrity_proven": u.integrity_proven,
        "pertinent_sabesp": u.eligible_target,
        "pertinence_review": u.pertinence_review,
        "exclude_other_entity": u.exclude_other_entity,
        "exclude_incidental": u.exclude_incidental,
        "quarantine": u.quarantine_documental,
        "jobs_audited": u.jobs_audited,
        "jobs_not_applicable": None,
    }


def build_full_recollection_inventory(
    *,
    backlog_path: Path | None = None,
    collection_round: str = _COLLECTION_ROUND,
    exclude_running: bool = True,
) -> dict[str, Any]:
    generated_at = datetime.now(_TZ).isoformat()
    sources = campaign_source_keys()
    backlog_jobs = _load_backlog_jobs(backlog_path)
    manifest_runs = iter_manifest_runs(collection_round=collection_round)
    manifest_run_ids = {r.run_id for r in manifest_runs}

    ri_index = load_ri_sidecar_index(
        campaign_id=_CAMPAIGN,
        run_ids=manifest_run_ids,
    )
    cvm_index = load_cvm_sidecar_index(
        campaign_id=_CAMPAIGN,
        run_ids=manifest_run_ids,
    )
    regulator_index = load_regulator_sidecar_index(
        campaign_id=_CAMPAIGN,
        site_keys=_REGULATORY_INSTITUTIONAL_SOURCES,
        run_ids=manifest_run_ids,
    )
    cms_portal_index = load_regulator_sidecar_index(
        campaign_id=_CAMPAIGN,
        site_keys=_CMS_PORTAL_SOURCES,
        run_ids=manifest_run_ids,
    )

    by_job: dict[str, list[RunLineage]] = defaultdict(list)
    for run in manifest_runs:
        if run.job_id:
            by_job[run.job_id].append(run)

    running_jobs: set[str] = set()
    if exclude_running and backlog_jobs:
        for jid, job in backlog_jobs.items():
            if str(job.get("execution_state") or "") == "running":
                running_jobs.add(jid)

    job_reports: list[dict[str, Any]] = []
    source_universes_audited: dict[str, _SourceUniverse] = {s: _SourceUniverse() for s in sources}
    source_universes_candidate: dict[str, _SourceUniverse] = {s: _SourceUniverse() for s in sources}
    source_universes_operational: dict[str, _SourceUniverse] = {
        s: _SourceUniverse() for s in sources
    }
    global_ids_audited: set[str] = set()
    global_dedupe_audited: set[str] = set()
    global_urls_audited: set[str] = set()
    global_texts_audited: set[str] = set()
    global_ids_candidate: set[str] = set()
    global_dedupe_candidate: set[str] = set()
    global_urls_candidate: set[str] = set()
    global_texts_candidate: set[str] = set()
    global_ids_operational: set[str] = set()
    global_dedupe_operational: set[str] = set()
    global_urls_operational: set[str] = set()
    global_texts_operational: set[str] = set()
    reconciled_job_ids: list[str] = []

    for jid, job in sorted(backlog_jobs.items()):
        if job.get("collection_round") != collection_round:
            continue
        source = str(job.get("source") or "")
        exec_state = str(job.get("execution_state") or "")
        running_overlay = exclude_running and jid in running_jobs
        stable_queued = exec_state == "queued" and job_has_stable_attempt_artifacts(job)
        lineage = by_job.get(jid, [])
        run_ids_probe = _lineage_runs_for_job(
            job, manifest_runs, manifest_run_ids=manifest_run_ids
        )
        if running_overlay and not run_ids_probe:
            job_reports.append(
                {
                    "job_id": jid,
                    "source": source,
                    "interval_label": job.get("interval_label"),
                    "execution_state": "running",
                    "skipped": "active_backlog_job",
                }
            )
            continue
        complementary_only = (
            bool(run_ids_probe)
            and exec_state == "queued"
            and not stable_queued
            and int(job.get("attempts") or 0) == 0
        )
        allow_running_lineage = running_overlay and bool(run_ids_probe)
        if (
            exec_state not in {"exited", "interrupted", "failed"}
            and not stable_queued
            and not complementary_only
            and not allow_running_lineage
        ):
            continue
        if (
            exec_state != "exited"
            and not stable_queued
            and not complementary_only
            and not allow_running_lineage
        ):
            job_reports.append(
                {
                    "job_id": jid,
                    "source": source,
                    "execution_state": job.get("execution_state"),
                    "coverage_state": job.get("coverage_state"),
                    "note": "sem_auditoria_corpus_sem_exited",
                }
            )
            continue
        run_ids_lineage = run_ids_probe
        canonical = _canonical_run_for_job(
            job, lineage, eligible_run_ids=run_ids_lineage
        )
        if not canonical and run_ids_lineage:
            canonical = run_ids_lineage[-1]
        if not canonical:
            continue
        since = str(job.get("since") or "")[:10]
        until = str(job.get("until") or "")[:10]
        csv_path = resolve_run_csv(campaign_id=_CAMPAIGN, run_id=canonical, source=source)
        audit = audit_csv_file(csv_path, window_since=since, window_until=until)
        merged = _merge_job_documents(
            run_ids=run_ids_lineage or [canonical],
            source=source,
            since=since,
            until=until,
            ri_index=ri_index,
            cvm_index=cvm_index,
            regulator_index=regulator_index,
            cms_portal_index=cms_portal_index,
        )
        job_reports.append(
            {
                "job_id": jid,
                "source": source,
                "interval_label": job.get("interval_label"),
                "since": since,
                "until": until,
                "execution_state": job.get("execution_state"),
                "coverage_state": job.get("coverage_state"),
                "operational_disposition": job.get("operational_disposition"),
                "canonical_run_id": canonical,
                "lineage_run_ids": run_ids_lineage,
                "campaign_revision": job.get("campaign_revision"),
                "csv_audit": audit,
                "dedupe_merge": merged,
                "stable_queued_attempt": stable_queued,
                "complementary_only": complementary_only,
                "active_backlog_overlay": running_overlay,
            }
        )
        view_job = _job_for_inventory_views(job, running_overlay=running_overlay)
        if job_in_inventory_view(
            view_job,
            "operational",
            stable_queued=stable_queued,
            complementary_only=complementary_only,
        ):
            reconciled_job_ids.append(jid)
        view_specs = (
            (
                "audited",
                source_universes_audited,
                global_ids_audited,
                global_dedupe_audited,
                global_urls_audited,
                global_texts_audited,
                "pertinent_target_view",
            ),
            (
                "candidate",
                source_universes_candidate,
                global_ids_candidate,
                global_dedupe_candidate,
                global_urls_candidate,
                global_texts_candidate,
                "pertinent_proven_only",
            ),
            (
                "operational",
                source_universes_operational,
                global_ids_operational,
                global_dedupe_operational,
                global_urls_operational,
                global_texts_operational,
                "pertinent_target_view",
            ),
        )
        for view, uni_map, g_ids, g_dedupe, g_urls, g_texts, pertinent_key in view_specs:
            if not job_in_inventory_view(
                view_job,
                view,
                stable_queued=stable_queued,
                complementary_only=complementary_only,
            ):
                continue
            uni = uni_map.setdefault(source, _SourceUniverse())
            uni.jobs_audited += 1
            uni.occurrences += int(merged.get("occurrences_all_runs") or 0)
            uni.structural_basic_ok += int(merged.get("structurally_ok") or 0)
            uni.integrity_proven += int(merged.get("integrity_proven_count") or 0)
            uni.eligible_target += int(merged.get(pertinent_key) or 0)
            uni.pertinence_review += int(merged.get("pertinence_review") or 0)
            uni.exclude_other_entity += int(merged.get("exclude_other_entity") or 0)
            uni.exclude_incidental += int(merged.get("exclude_incidental") or 0)
            uni.quarantine_documental += int(merged.get("quarantine_documental") or 0)

    for report in job_reports:
        if report.get("skipped") or not report.get("dedupe_merge"):
            continue
        src = str(report["source"])
        since = str(report.get("since") or "")
        until = str(report.get("until") or "")
        backlog_job = backlog_jobs.get(str(report.get("job_id") or ""), {})
        if report.get("active_backlog_overlay"):
            backlog_job = _job_for_inventory_views(backlog_job or report, running_overlay=True)
        lineage_run_ids = list(report.get("lineage_run_ids") or [report.get("canonical_run_id")])
        view_specs2 = (
            ("audited", source_universes_audited, global_ids_audited, global_dedupe_audited, global_urls_audited, global_texts_audited),
            ("candidate", source_universes_candidate, global_ids_candidate, global_dedupe_candidate, global_urls_candidate, global_texts_candidate),
            ("operational", source_universes_operational, global_ids_operational, global_dedupe_operational, global_urls_operational, global_texts_operational),
        )
        stable_flag = bool(report.get("stable_queued_attempt"))
        comp_flag = bool(report.get("complementary_only"))
        reconciled = list((report.get("dedupe_merge") or {}).get("reconciled_documents") or [])
        seen_row_keys: set[tuple[str, str]] = set()
        for doc in reconciled:
            run_id = str(doc.get("run_id") or "")
            rid = str(doc.get("record_id") or "").strip()
            terminal = str(doc.get("terminal_disposition") or "")
            row = _csv_row_by_record_id(run_id=run_id, source=src, record_id=rid) if rid else None
            if row is None:
                row = {
                    "id": rid,
                    "url": str(doc.get("url") or ""),
                    "noticia": "",
                }
            dedupe = dedupe_key(row) or (f"id:{rid}" if rid else "")
            if not dedupe:
                continue
            for view, uni_map, g_ids, g_dedupe, g_urls, g_texts in view_specs2:
                if not job_in_inventory_view(
                    backlog_job or report,
                    view,
                    stable_queued=stable_flag,
                    complementary_only=comp_flag,
                ):
                    continue
                allow_missing = view != "candidate"
                in_win, _ = _row_in_window(
                    row, since, until, allow_missing_date=allow_missing
                )
                if not in_win:
                    continue
                if view == "candidate" and terminal != "eligible_proven":
                    continue
                row_key = (view, dedupe)
                if row_key in seen_row_keys:
                    continue
                seen_row_keys.add(row_key)
                uni = uni_map.setdefault(src, _SourceUniverse())
                dkey = dedupe
                if rid:
                    uni.record_ids.add(f"{src}::{rid}")
                    g_ids.add(f"{src}::{rid}")
                if dkey:
                    uni.dedupe_keys.add(f"{src}::{dkey}")
                    g_dedupe.add(f"{src}::{dkey}")
                url_key = url_identity_key(str(row.get("url") or doc.get("url") or ""))
                if url_key:
                    uni.url_keys.add(url_key)
                    g_urls.add(url_key)
                body = (row.get("noticia") or "").strip()
                if body:
                    digest = hashlib.sha256(body.encode("utf-8")).hexdigest()
                    uni.text_shas.add(digest)
                    g_texts.add(digest)

    def _pack_view(
        uni_map: dict[str, _SourceUniverse],
        g_ids: set[str],
        g_dedupe: set[str],
        g_urls: set[str],
        g_texts: set[str],
        *,
        view: str,
    ) -> dict[str, Any]:
        table = {
            s: _universe_to_source_row(uni_map[s], not_applicable=uni_map[s].jobs_audited == 0)
            for s in sources
        }
        eligible_sum = sum(int(r.get("pertinent_sabesp") or 0) for r in table.values())
        proven_sum = sum(int(r.get("integrity_proven") or 0) for r in table.values())
        occ_sum = sum(
            int((report.get("dedupe_merge") or {}).get("occurrences_all_runs") or 0)
            for report in job_reports
            if report.get("dedupe_merge")
            and job_in_inventory_view(
                backlog_jobs.get(str(report.get("job_id") or ""), report),
                view,
                stable_queued=bool(report.get("stable_queued_attempt")),
                complementary_only=bool(report.get("complementary_only")),
            )
        )
        return {
            "by_source": table,
            "global_metrics": {
                "occurrences_in_audited_jobs": occ_sum,
                "distinct_record_ids": len(g_ids),
                "distinct_dedupe_keys": len(g_dedupe),
                "distinct_urls_identity": len(g_urls),
                "distinct_text_sha256": len(g_texts),
                "eligible_terminal_from_jobs": eligible_sum,
                "integrity_proven_from_jobs": proven_sum,
            },
        }

    audited_view = _pack_view(
        source_universes_audited,
        global_ids_audited,
        global_dedupe_audited,
        global_urls_audited,
        global_texts_audited,
        view="audited",
    )
    candidate_view = _pack_view(
        source_universes_candidate,
        global_ids_candidate,
        global_dedupe_candidate,
        global_urls_candidate,
        global_texts_candidate,
        view="candidate",
    )
    operational_view = _pack_view(
        source_universes_operational,
        global_ids_operational,
        global_dedupe_operational,
        global_urls_operational,
        global_texts_operational,
        view="operational",
    )
    source_table = audited_view["by_source"]
    global_metrics = dict(candidate_view["global_metrics"])
    global_metrics["distinct_urls_normalized"] = global_metrics.get("distinct_urls_identity")

    cvm_candidate = candidate_view["by_source"].get("cvm_ipe") or {}
    cvm_operational = operational_view["by_source"].get("cvm_ipe") or {}
    cvm_matrix_gap = {
        "candidate_distinct_dedupe_keys": cvm_candidate.get("distinct_dedupe_keys"),
        "operational_distinct_dedupe_keys": cvm_operational.get("distinct_dedupe_keys"),
        "candidate_jobs_audited": cvm_candidate.get("jobs_audited"),
        "operational_jobs_audited": cvm_operational.get("jobs_audited"),
        "note": "Matriz mensal CVM agrega células; inventário dedupe por job — comparar via views.",
    }

    payload = {
        "schema_version": "full_recollection_inventory_v2",
        "generated_at": generated_at,
        "timezone": "America/Sao_Paulo",
        "campaign_id": _CAMPAIGN,
        "collection_round": collection_round,
        "inventory_rules_version": _INVENTORY_RULES_VERSION,
        "temporal_cut_note": "Janela por job clipada ao backlog; corte operacional 2026-12-07",
        "sources_expected": list(sources),
        "manifest_runs_indexed": len(manifest_runs),
        "running_jobs_excluded": sorted(running_jobs),
        "jobs": job_reports,
        "by_source": source_table,
        "global_metrics": global_metrics,
        "global_distinct_dedupe_keys": global_metrics.get("distinct_dedupe_keys"),
        "inventory_views": {
            "audited": audited_view,
            "candidate": candidate_view,
            "operational": operational_view,
        },
        "matrix_inventory_reconcile_note": (
            "Matriz mensal agrega células (ex. 3061 linhas); inventário audited soma "
            "ocorrências em jobs exited (ex. 3231) — delta esperado por dedupe entre runs "
            "e janelas por job, não por soma de colunas distinct_*."
        ),
        "reconciled_job_ids": sorted(set(reconciled_job_ids)),
        "source_matrix_reconcile": {"cvm_ipe": cvm_matrix_gap},
        "provenance": {
            "backlog": (
                backlog_path.resolve().relative_to(PROJECT_ROOT.resolve()).as_posix()
                if backlog_path and backlog_path.is_file()
                and backlog_path.resolve().is_relative_to(PROJECT_ROOT.resolve())
                else (backlog_path.as_posix() if backlog_path else None)
            ),
            "manifest_filter": f"run_manifest.collection_round=={collection_round}",
        },
        "candidate_subset_checks": {
            "audited_distinct_record_ids": len(global_ids_audited),
            "candidate_distinct_record_ids": len(global_ids_candidate),
            "candidate_subset_of_audited_ids": global_ids_candidate.issubset(global_ids_audited),
            "candidate_ids_missing_from_audited_count": len(
                global_ids_candidate - global_ids_audited
            ),
            "candidate_ids_missing_sample": sorted(global_ids_candidate - global_ids_audited)[:50],
        },
    }
    return payload


def build_summary(payload: dict[str, Any]) -> dict[str, Any]:
    views = payload.get("inventory_views") or {}
    audited_by = (views.get("audited") or {}).get("by_source") or payload.get("by_source") or {}
    candidate_by = (views.get("candidate") or {}).get("by_source") or {}
    audited_gm = (views.get("audited") or {}).get("global_metrics") or {}
    candidate_gm = (views.get("candidate") or {}).get("global_metrics") or {}

    def _totals(table: dict[str, Any]) -> dict[str, int]:
        totals_occ = Counter()
        for row in table.values():
            if row.get("jobs_not_applicable"):
                continue
            totals_occ["occurrences"] += int(row.get("occurrences") or 0)
            totals_occ["structurally_ok"] += int(row.get("structurally_ok") or 0)
            totals_occ["integrity_proven"] += int(row.get("integrity_proven") or 0)
            totals_occ["pertinent_sabesp"] += int(row.get("pertinent_sabesp") or 0)
            totals_occ["pertinence_review"] += int(row.get("pertinence_review") or 0)
            totals_occ["exclude_other_entity"] += int(row.get("exclude_other_entity") or 0)
            totals_occ["exclude_incidental"] += int(row.get("exclude_incidental") or 0)
            totals_occ["quarantine"] += int(row.get("quarantine") or 0)
        return dict(totals_occ)

    return {
        "schema_version": "full_recollection_inventory_summary_v2",
        "generated_at": payload.get("generated_at"),
        "collection_round": payload.get("collection_round"),
        "inventory_rules_version": payload.get("inventory_rules_version"),
        "sources_with_jobs_audited": sum(
            1 for r in audited_by.values() if int(r.get("jobs_audited") or 0) > 0
        ),
        "totals_audited_view": _totals(audited_by),
        "totals_candidate_view": _totals(candidate_by) if candidate_by else {},
        "global_universes_audited": audited_gm,
        "global_universes_candidate": candidate_gm,
        "by_source_audited": audited_by,
        "by_source_candidate": candidate_by,
        "global_distinct_dedupe_keys_audited": audited_gm.get("distinct_dedupe_keys"),
        "global_distinct_dedupe_keys_candidate": candidate_gm.get("distinct_dedupe_keys"),
        "inventory_sha256": hashlib.sha256(
            json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()
        ).hexdigest(),
        "denominator_note": (
            "B.28: separar universos — totais_audited_view vs global_universes_audited "
            "(ocorrências/IDs/hashes auditados); totais_candidate_view vs global_universes_candidate "
            "(IDs/hashes candidatos). Integridade comprovada no agregado auditado não é métrica "
            "exclusiva dos candidatos. Runs complementary_discovery entram pela linhagem de manifesto."
        ),
        "candidate_subset_of_audited_ids": (payload.get("candidate_subset_checks") or {}).get(
            "candidate_subset_of_audited_ids"
        ),
        "candidate_ids_missing_from_audited_count": (payload.get("candidate_subset_checks") or {}).get(
            "candidate_ids_missing_from_audited_count"
        ),
        "candidate_distinct_record_ids": (payload.get("candidate_subset_checks") or {}).get(
            "candidate_distinct_record_ids"
        ),
        "audited_distinct_record_ids": (payload.get("candidate_subset_checks") or {}).get(
            "audited_distinct_record_ids"
        ),
        "candidate_ids_missing_sample": (payload.get("candidate_subset_checks") or {}).get(
            "candidate_ids_missing_sample"
        ),
    }


def render_quality_report_md(payload: dict[str, Any], *, wave: str = "B.16") -> str:
    summary = build_summary(payload)
    gm = summary.get("global_universes_audited") or summary.get("global_universes") or {}
    lines = [
        f"# Relatório de qualidade — recoleta `{payload.get('collection_round')}` ({wave})",
        "",
        f"Gerado em: {payload.get('generated_at')} ({payload.get('timezone')}).",
        f"Versão das regras: `{payload.get('inventory_rules_version')}`.",
        "",
        "## Tabela por fonte (14 canais)",
        "",
        "| Fonte | Ocorrências | IDs distintos | Textos distintos | Íntegros (básico) | Comprovados | Pertinentes | Revisão | Excl. outra ent. | Quarentena doc. |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for src in payload.get("sources_expected") or []:
        row = (payload.get("by_source") or {}).get(src) or {}
        if row.get("jobs_not_applicable"):
            lines.append(f"| {src} | — | — | — | — | — | — | — | — | — |")
            continue
        lines.append(
            f"| {src} | {row.get('occurrences', 0)} | {row.get('distinct_ids', 0)} | "
            f"{row.get('distinct_texts', 0)} | {row.get('structurally_ok', 0)} | "
            f"{row.get('integrity_proven', 0)} | {row.get('pertinent_sabesp', 0)} | "
            f"{row.get('pertinence_review', 0)} | {row.get('exclude_other_entity', 0)} | "
            f"{row.get('quarantine', 0)} |"
        )
    lines.extend(
        [
            "",
            "## Universos globais (não somar por trimestre)",
            "",
            f"- Ocorrências em jobs auditados: {gm.get('occurrences_in_audited_jobs')}",
            f"- IDs distintos globais: {gm.get('distinct_record_ids')}",
            f"- Chaves dedupe globais: {gm.get('distinct_dedupe_keys')}",
            f"- Textos distintos (SHA-256): {gm.get('distinct_text_sha256')}",
            f"- Integridade comprovada (jobs): {gm.get('integrity_proven_from_jobs')}",
            "",
            "## Errata B.15",
            "",
            "Contagens `distinct_ids`/`distinct_texts` somadas por trimestre no B.15 superestimavam "
            "unicidade global; exclusões `other_entity_primary` não apareciam na coluna quarentena.",
            "",
            "## Errata inventário B.14 (benchmark)",
            "",
            "O arquivo `benchmark_inventory_individual_b14_20261208.json` reflete o benchmark "
            "de desenvolvimento (214 registros), **não** a recoleta `full_recollection_b11`.",
            "",
            "## Errata métricas CVM (B.25)",
            "",
            "Em `cvm_ipe`, a coluna **Comprovados** conta documentos com sidecar PDF íntegro "
            "(p.ex. 896); **Pertinentes** aplica o filtro de alvo Sabesp na visão de campanha "
            "(p.ex. 811). A diferença é pertinência, não falha de sidecar. O documento "
            "984465 depende de OCR (`tesseract`) quando o texto não está no sidecar.",
            "",
        ]
    )
    return "\n".join(lines)