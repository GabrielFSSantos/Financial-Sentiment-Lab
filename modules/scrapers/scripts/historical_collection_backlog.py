#!/usr/bin/env python3
"""Backlog persistente de coleta histórica — orquestra collect_matrix."""

from __future__ import annotations

import argparse
import csv
import errno
import hashlib
import json
from collections import Counter
import os
import re
import shutil
import subprocess
import sys
import uuid

import yaml
from calendar import monthrange
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path
from typing import Any, Iterator, Mapping
from zoneinfo import ZoneInfo

from modules.scrapers import PROJECT_ROOT
from modules.scrapers.campaign.coverage_consolidation import (
    QUEUED_JOB_COVERAGE_PRESERVE,
    disposition_for_coverage,
    filter_entries_for_job,
    consolidate_coverage_from_cells,
    consolidate_quarter_job_coverage,
    coverage_state_blocks_requeue,
    SCOPE_VERIFIED_COMPLETE,
    validate_run_manifest,
)
from modules.scrapers.campaign.coverage_status import COVERAGE_RECOVERY_INCOMPLETE
from modules.scrapers.campaign.time_windows import month_window_count
from modules.scrapers.campaign.csv_run_audit import resolve_run_csv
from modules.scrapers.schema.csv import read_csv
from modules.scrapers.scripts.build_global_coverage_matrix import build_matrix
from modules.scrapers.campaign.collection_execution_manifest import (
    campaign_effective_until,
    load_execution_manifest,
    manifest_collection_round,
    manifest_temporal_summary,
    resolve_execution_manifest_path,
)

_JOB_IDENTITY_KEYS = (
    "collection_round",
    "campaign_revision",
    "execution_manifest",
    "execution_manifest_sha256",
    "effective_until",
)
from modules.scrapers.campaign.loader import (
    campaign_fingerprint,
    load_campaign,
    patch_run_manifest_fields,
    probe_run_manifest,
    read_run_manifest,
)
from modules.scrapers.recollection.inventory import job_has_stable_attempt_artifacts

_MAX_ATTEMPTS_PER_JOB = 5
_RECOVERY_EXHAUSTED_NOTE = (
    "max_attempts_exhausted; recovery_incomplete requer diagnóstico direcionado (não re-tentativa cega)"
)
_EXIT_CONFIG_INCOMPATIBLE = 4
_B14_REVISION = "b14_20261208"
_LEGACY_CAMPAIGN_REVISIONS = frozenset(
    {"", "b11_20261207", "b12_20261207", "b13_20261208"}
)

_TZ = ZoneInfo("America/Sao_Paulo")
_CAMPAIGN_ID = "sabesp_expansao_2026"
_CAMPAIGN_YAML = PROJECT_ROOT / f"configs/campaigns/sabesp_expansao_2026/campaign.yaml"
_SNAPSHOT_B6 = PROJECT_ROOT / "docs/research_trail/historical_collection_backlog_b6.json"
_OPERATIONAL = (
    PROJECT_ROOT / f"data/campaigns/{_CAMPAIGN_ID}/operational/historical_collection_backlog.json"
)
_LOCK = _OPERATIONAL.parent / "historical_collection_backlog.lock"
_STOP_AFTER_BATCH = _OPERATIONAL.parent / "historical_collection_backlog.stop_after_batch"
_SOURCE_POLICY = _OPERATIONAL.parent / "source_collection_policy.json"

_JOURNALISTIC = frozenset(
    {
        "g1_economia",
        "valor",
        "money_times",
        "infomoney",
        "exame",
        "agencia_brasil",
        "midia_ninja",
        "agencia_publica",
    }
)
_STATES_NEED_WORK = frozenset(
    {
        "not_executed",
        "discovery_incomplete",
        "discovery_failed",
        "recovery_incomplete",
        "partial_window_coverage",
        "partial_limit_reached",
        "candidates_none_eligible",
        "no_candidates_found",
    }
)
_SOURCE_PRIORITY: dict[str, int] = {
    "infomoney": 10,
    "money_times": 11,
    "exame": 12,
    "cvm_ipe": 20,
    "sabesp_ri": 21,
    "sabesp_noticias": 25,
    "arsesp": 30,
    "cetesb": 31,
    "mp_sp": 32,
    "g1_economia": 50,
    "valor": 51,
    "midia_ninja": 60,
    "agencia_brasil": 90,
    "agencia_publica": 91,
}
_CAMPAIGN_SINCE = date(2022, 5, 2)
_CAMPAIGN_PLANNED_END = date(2026, 12, 31)


def _execution_identity(
    manifest: dict[str, Any] | None = None,
    *,
    manifest_path: Path | None = None,
) -> dict[str, Any]:
    man = manifest if manifest is not None else load_execution_manifest()
    path = manifest_path or resolve_execution_manifest_path()
    rel = path.relative_to(PROJECT_ROOT).as_posix()
    temporal = manifest_temporal_summary(man)
    sha = hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else ""
    return {
        "collection_round": manifest_collection_round(man),
        "campaign_revision": str(man.get("campaign_revision") or _B14_REVISION),
        "execution_manifest": rel,
        "execution_manifest_sha256": sha,
        "effective_until": temporal["effective_until"],
    }


def _apply_identity_to_job(
    job: dict[str, Any],
    identity: Mapping[str, Any],
    *,
    mark_unverified: bool = False,
) -> None:
    for key in _JOB_IDENTITY_KEYS:
        val = identity.get(key)
        if val and not job.get(key):
            job[key] = val
            if mark_unverified:
                job.setdefault("identity_provenance", {})[key] = "backfill_unverified"


def _job_has_prior_attempt(job: Mapping[str, Any]) -> bool:
    return int(job.get("attempts") or 0) > 0


def _manifest_identity_backfill_allowed(job: Mapping[str, Any]) -> bool:
    """Não reescreve manifestos históricos com identidade inferida no reconcile."""
    if str(job.get("execution_state") or "") == "running":
        return False
    if not _job_has_prior_attempt(job):
        return True
    provenance = job.get("identity_provenance") or {}
    if any(provenance.get(k) == "backfill_unverified" for k in _JOB_IDENTITY_KEYS):
        return False
    run_root = _job_run_root(job)
    existing = read_run_manifest(run_root)
    if existing and any(existing.get(k) for k in ("collection_round", "campaign_revision")):
        return False
    return bool(job.get("identity_attested_at_run"))


def _backfill_backlog_identity(data: dict[str, Any]) -> None:
    identity = {
        key: data.get(key)
        for key in _JOB_IDENTITY_KEYS
        if data.get(key)
    }
    if not identity.get("collection_round"):
        try:
            identity = _execution_identity()
        except (OSError, json.JSONDecodeError, TypeError, ValueError):
            return
    for key in _JOB_IDENTITY_KEYS:
        if identity.get(key) and not data.get(key):
            data[key] = identity[key]
    for job in data.get("jobs") or []:
        if not isinstance(job, dict):
            continue
        if str(job.get("execution_state") or "") == "running":
            continue
        if _job_has_prior_attempt(job):
            _apply_identity_to_job(job, identity, mark_unverified=True)
        else:
            _apply_identity_to_job(job, identity)


def _today() -> date:
    return datetime.now(_TZ).date()


def _now_iso() -> str:
    return datetime.now(_TZ).isoformat()


def _hostname() -> str:
    return os.uname().nodename


def stop_after_batch_requested() -> bool:
    return _STOP_AFTER_BATCH.is_file()


def request_stop_after_batch(*, note: str = "") -> None:
    _STOP_AFTER_BATCH.parent.mkdir(parents=True, exist_ok=True)
    payload = {"requested_at": _now_iso(), "host": _hostname(), "note": note.strip()}
    _STOP_AFTER_BATCH.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def clear_stop_after_batch() -> None:
    _STOP_AFTER_BATCH.unlink(missing_ok=True)


class SourcePolicyError(RuntimeError):
    """Política de fontes ilegível — fail-closed (não reativar suspensões)."""


def _load_source_policy(*, strict: bool = False) -> dict[str, Any]:
    if not _SOURCE_POLICY.is_file():
        return {"schema_version": "source_collection_policy_v1", "suspended": {}}
    try:
        data = json.loads(_SOURCE_POLICY.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        if strict:
            raise SourcePolicyError(
                "source_collection_policy.json ilegível; corrija o JSON antes de nova coleta"
            ) from exc
        return {
            "schema_version": "source_collection_policy_v1",
            "suspended": {},
            "_corrupt": True,
        }
    if not isinstance(data, dict):
        if strict:
            raise SourcePolicyError("source_collection_policy.json: raiz deve ser objeto")
        return {"schema_version": "source_collection_policy_v1", "suspended": {}, "_corrupt": True}
    data.setdefault("suspended", {})
    if not isinstance(data["suspended"], dict):
        if strict:
            raise SourcePolicyError("source_collection_policy.json: suspended inválido")
        data["_corrupt"] = True
    return data


def _save_source_policy(data: dict[str, Any]) -> None:
    _SOURCE_POLICY.parent.mkdir(parents=True, exist_ok=True)
    payload = dict(data)
    payload.pop("_corrupt", None)
    payload["updated_at"] = _now_iso()
    tmp = _SOURCE_POLICY.with_name(f"{_SOURCE_POLICY.name}.{uuid.uuid4().hex}.tmp")
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(_SOURCE_POLICY)


def assert_source_policy_readable() -> None:
    _load_source_policy(strict=True)


def source_is_suspended(source: str) -> bool:
    policy = _load_source_policy()
    if policy.get("_corrupt"):
        return True
    suspended = (policy.get("suspended") or {}).get(source) or {}
    return bool(suspended.get("active"))


def infer_systematic_zero_row_suspensions(jobs: list[dict[str, Any]]) -> dict[str, str]:
    """Detecta fonte com tentativas repetidas sem linhas persistidas (mesma estratégia)."""
    by_src: dict[str, list[dict[str, Any]]] = {}
    for job in jobs:
        src = str(job.get("source") or "")
        if not src:
            continue
        by_src.setdefault(src, []).append(job)
    reasons: dict[str, str] = {}
    for src, group in by_src.items():
        zero_streak = 0
        for job in sorted(group, key=lambda j: (j.get("since") or "", j.get("attempts") or 0)):
            if str(job.get("execution_state") or "") not in {"exited", "failed"}:
                continue
            attempts = int(job.get("attempts") or 0)
            if attempts < 2:
                continue
            run_id = str(job.get("run_id") or "")
            if not run_id:
                continue
            count = logical_csv_record_count(run_id, src)
            if count is None:
                continue
            cov = str(job.get("coverage_state") or "")
            if count == 0 and cov in {
                "partial_limit_reached",
                "discovery_incomplete",
                "recovery_incomplete",
                "discovery_failed",
                "failed_extraction",
            }:
                zero_streak += 1
            else:
                zero_streak = 0
            if zero_streak >= 2:
                reasons[src] = (
                    "systematic_zero_row_repeats; suspender retries cegos até diagnóstico/rota nova"
                )
                break
    return reasons


def suspend_source(source: str, *, reason: str, mechanism: str = "manual") -> None:
    policy = _load_source_policy(strict=True)
    suspended = policy.setdefault("suspended", {})
    suspended[source] = {
        "active": True,
        "reason": reason,
        "since": _now_iso(),
        "mechanism": mechanism,
    }
    _save_source_policy(policy)


def resume_source(
    source: str,
    *,
    reason: str,
    campaign_revision: str | None = None,
    validation_note: str | None = None,
) -> None:
    policy = _load_source_policy(strict=True)
    suspended = policy.setdefault("suspended", {})
    prior = dict(suspended.get(source) or {})
    history = policy.setdefault("resume_history", [])
    if not isinstance(history, list):
        history = []
        policy["resume_history"] = history
    history.append(
        {
            "source": source,
            "prior": prior,
            "reason": reason,
            "campaign_revision": campaign_revision,
            "validation_note": validation_note,
            "resumed_at": _now_iso(),
        }
    )
    if source in suspended:
        entry = dict(suspended[source])
        entry["active"] = False
        entry["resumed_at"] = _now_iso()
        entry["resume_reason"] = reason
        suspended[source] = entry
    _save_source_policy(policy)


def apply_source_policy_from_backlog(backlog_path: Path) -> dict[str, Any]:
    data = _load_backlog(backlog_path)
    jobs = data.get("jobs") or []
    inferred = infer_systematic_zero_row_suspensions(jobs)
    policy = _load_source_policy()
    suspended = policy.setdefault("suspended", {})
    for src, reason in inferred.items():
        entry = suspended.setdefault(src, {})
        if not entry.get("active"):
            entry.update(
                {
                    "active": True,
                    "reason": reason,
                    "since": _now_iso(),
                    "mechanism": "infer_systematic_zero_row",
                }
            )
    sabesp_jobs = [
        j
        for j in jobs
        if str(j.get("source") or "") == "sabesp_noticias"
        and str(j.get("execution_state") or "") == "exited"
        and int(j.get("attempts") or 0) >= 2
    ]
    sabesp_zero = sum(
        1
        for j in sabesp_jobs
        if (logical_csv_record_count(str(j.get("run_id") or ""), "sabesp_noticias") or 0) == 0
    )
    if sabesp_zero >= 2 and not (suspended.get("sabesp_noticias") or {}).get("active"):
        suspended["sabesp_noticias"] = {
            "active": True,
            "reason": "B.20/B.21 zero-row repeats em partial_limit_reached — diagnóstico antes de retry",
            "since": _now_iso(),
            "mechanism": "backlog_aggregate_zero_row",
            "evidence_jobs": sabesp_zero,
        }
    _save_source_policy(policy)
    return policy


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _proc_cmdline(pid: int) -> str:
    try:
        raw = (Path("/proc") / str(pid) / "cmdline").read_bytes()
    except OSError:
        return ""
    return raw.replace(b"\0", b" ").decode("utf-8", errors="ignore")


def _cmdline_matches_job(cmdline: str, job: Mapping[str, Any]) -> bool:
    if "collect_matrix" not in cmdline:
        return False
    run_id = str(job.get("run_id") or "")
    if not run_id or run_id not in cmdline:
        return False
    attempt_id = str(job.get("current_attempt_id") or "")
    if attempt_id and attempt_id in cmdline:
        return True
    job_id = str(job.get("job_id") or "")
    if job_id and job_id in cmdline:
        return True
    return True


def _find_collect_matrix_pid(run_id: str) -> int | None:
    """Localiza subprocesso collect_matrix sobrevivente (start_new_session)."""
    if not run_id.strip():
        return None
    proc_root = Path("/proc")
    if not proc_root.is_dir():
        return None
    for entry in proc_root.iterdir():
        if not entry.name.isdigit():
            continue
        pid = int(entry.name)
        cmdline = _proc_cmdline(pid)
        if "collect_matrix" not in cmdline or run_id not in cmdline:
            continue
        if _pid_alive(pid):
            return pid
    return None


def _find_collect_matrix_pid_for_job(job: Mapping[str, Any]) -> int | None:
    run_id = str(job.get("run_id") or "")
    if not run_id.strip():
        return None
    proc_root = Path("/proc")
    if not proc_root.is_dir():
        return None
    for entry in proc_root.iterdir():
        if not entry.name.isdigit():
            continue
        pid = int(entry.name)
        if not _pid_alive(pid):
            continue
        if _cmdline_matches_job(_proc_cmdline(pid), job):
            return pid
    return None


def derive_running_job_status(job: Mapping[str, Any]) -> str:
    """Estado derivado para jobs ``running`` no host atual."""
    if str(job.get("execution_state") or "") != "running":
        return str(job.get("execution_state") or "unknown")
    j_host = str(job.get("host") or "")
    if j_host and j_host != _hostname():
        return "running_remote"
    pid = job.get("pid")
    if pid and _pid_alive(int(pid)):
        if _cmdline_matches_job(_proc_cmdline(int(pid)), job):
            return "verified_live_running"
        return "stale_running"
    if _find_collect_matrix_pid_for_job(job):
        return "verified_live_running"
    return "stale_running"


def _reconcile_stale_local_running_unlocked(
    backlog_path: Path,
) -> dict[str, Any]:
    data = _load_backlog(backlog_path)
    jobs: list[dict[str, Any]] = data.get("jobs") or []
    summary: dict[str, Any] = {"reconciled": 0, "live_running": 0, "reattached_pid": 0}
    dirty = False
    for job in jobs:
        if job.get("execution_state") != "running":
            continue
        derived = derive_running_job_status(job)
        if derived == "running_remote":
            summary["live_running"] += 1
            continue
        if derived == "verified_live_running":
            summary["live_running"] += 1
            if not job.get("pid"):
                recovered = _find_collect_matrix_pid_for_job(job)
                if recovered:
                    job["pid"] = recovered
                    summary["reattached_pid"] += 1
                    dirty = True
            continue
        if derived != "stale_running":
            continue
        before = (
            job.get("execution_state"),
            job.get("pid"),
            job.get("operational_disposition"),
        )
        _recover_running_job_state(job)
        after = (
            job.get("execution_state"),
            job.get("pid"),
            job.get("operational_disposition"),
        )
        if before != after:
            summary["reconciled"] += 1
            dirty = True
    if dirty:
        atomic_save_backlog(backlog_path, data)
    summary["states"] = _status_counts(jobs)
    return summary


def reconcile_stale_local_running(backlog_path: Path) -> dict[str, Any]:
    """Reidrata órfãos locais antes do supervisor aguardar ``running``."""
    try:
        with backlog_supervisor_lock():
            return _reconcile_stale_local_running_unlocked(backlog_path)
    except RuntimeError as exc:
        data = _load_backlog(backlog_path)
        jobs = data.get("jobs") or []
        live = sum(
            1
            for job in jobs
            if job.get("execution_state") == "running"
            and derive_running_job_status(job) == "verified_live_running"
        )
        return {
            "skipped": True,
            "reason": "lock_busy",
            "message": str(exc),
            "live_running": live,
            "states": _status_counts(jobs),
        }


def live_running_count(backlog_path: Path | None = None) -> int:
    path = backlog_path or _default_backlog_path()
    data = _load_backlog(path)
    return sum(
        1
        for job in (data.get("jobs") or [])
        if job.get("execution_state") == "running"
        and derive_running_job_status(job) == "verified_live_running"
    )


def count_actionable_jobs(
    jobs: list[dict[str, Any]],
    *,
    pass_modes: list[str] | None = None,
) -> int:
    modes = pass_modes or ["any"]
    seen: set[str] = set()
    for mode in modes:
        for job in select_runnable_jobs(
            jobs,
            sources=None,
            job_ids=None,
            interval_label=None,
            pass_mode=mode,
        ):
            jid = str(job.get("job_id") or "")
            if jid:
                seen.add(jid)
    return len(seen)


def _alive_collect_matrix_any() -> list[int]:
    """PIDs de collect_matrix ativos no host (evita supervisor concorrente)."""
    proc_root = Path("/proc")
    if not proc_root.is_dir():
        return []
    alive: list[int] = []
    for entry in proc_root.iterdir():
        if not entry.name.isdigit():
            continue
        pid = int(entry.name)
        try:
            raw = (entry / "cmdline").read_bytes()
        except OSError:
            continue
        cmdline = raw.replace(b"\0", b" ").decode("utf-8", errors="ignore")
        if "collect_matrix" in cmdline and _pid_alive(pid):
            alive.append(pid)
    return alive


def _matrix_summary_exit_code(
    run_id: str,
    *,
    attempt_id: str | None = None,
    backlog_job_id: str | None = None,
    attempt_started_at: str | None = None,
) -> int | None:
    if not run_id.strip():
        return None
    summary_path = (
        PROJECT_ROOT
        / f"outputs/campaigns/{_CAMPAIGN_ID}/scrape/{run_id}/matrix_summary.json"
    )
    if not summary_path.is_file():
        return None
    try:
        summary = json.loads(summary_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None
    if summary.get("run_id") and str(summary.get("run_id")) != run_id:
        return None
    summary_attempt = str(summary.get("collection_attempt_id") or "").strip()
    if attempt_id and summary_attempt and summary_attempt != attempt_id:
        return None
    if attempt_id and not summary_attempt:
        finished = str(summary.get("generated_at") or summary.get("finished_at") or "")
        if attempt_started_at and finished and finished < attempt_started_at:
            return None
    if backlog_job_id:
        summary_job = str(summary.get("backlog_job_id") or "").strip()
        if summary_job and summary_job != backlog_job_id:
            return None
    code = summary.get("process_exit_code")
    if code is None:
        return None
    try:
        return int(code)
    except (TypeError, ValueError):
        return None


def _complete_open_attempt_record(
    job: dict[str, Any],
    *,
    finished_at: str,
    exit_code: int | None,
    phase: str,
    extra: Mapping[str, Any] | None = None,
) -> None:
    """Fecha a última tentativa aberta (starting/running) de forma atômica no job."""
    if not job.get("attempt_history"):
        return
    last = job["attempt_history"][-1]
    if last.get("finished_at") is not None:
        return
    last["finished_at"] = finished_at
    last["exit_code"] = exit_code
    last["phase"] = phase
    if extra:
        last.update(dict(extra))


def _apply_post_run_job_state(job: dict[str, Any], exit_code: int) -> None:
    """Espelha pós-proc.wait de run_jobs para jobs recuperados por evidência."""
    attempt = int(job.get("attempts") or 0)
    job["exit_code"] = exit_code
    job["finished_at"] = _now_iso()
    job["pid"] = None
    job["execution_state"] = "exited" if exit_code == 0 else "failed"
    cov = assess_run_coverage(
        run_id=str(job["run_id"]),
        source=str(job["source"]),
        since=str(job["since"]),
        until=str(job["until"]),
        exit_code=exit_code,
        cells_expected=int(job.get("cells_targeted") or 0) or None,
    )
    job.update(cov)
    if exit_code != 0 and attempt < _MAX_ATTEMPTS_PER_JOB:
        job["operational_disposition"] = "needs_retry"
        job["execution_state"] = "queued"
    elif (
        not coverage_state_blocks_requeue(
            str(job.get("coverage_state") or ""),
            operational_disposition=str(job.get("operational_disposition") or ""),
        )
        and attempt < _MAX_ATTEMPTS_PER_JOB
    ):
        job["operational_disposition"] = job.get("operational_disposition") or "needs_retry"
        job["execution_state"] = "queued"
    else:
        apply_max_attempt_disposition(job)
    job["updated_at"] = _now_iso()
    attempt_id = job.get("current_attempt_id")
    extra = {
        "coverage_state": job.get("coverage_state"),
        "operational_disposition": job.get("operational_disposition"),
    }
    if job["attempt_history"] and (
        attempt_id is None or job["attempt_history"][-1].get("attempt_id") == attempt_id
    ):
        _complete_open_attempt_record(
            job,
            finished_at=job["finished_at"],
            exit_code=exit_code,
            phase="finished",
            extra=extra,
        )
    else:
        job["attempt_history"].append(
            {
                "attempt_id": attempt_id or f"recovered::{uuid.uuid4().hex[:8]}",
                "run_id": job.get("run_id"),
                "started_at": job.get("started_at"),
                "finished_at": job.get("finished_at"),
                "exit_code": exit_code,
                "log": job.get("log"),
                "phase": "finished",
                **extra,
            }
        )


def _finalize_running_job_from_evidence(job: dict[str, Any]) -> bool:
    """Supervisor morto com collect_matrix já concluído — reidrata estado do job."""
    run_id = str(job.get("run_id") or "")
    open_attempt = None
    if job.get("attempt_history"):
        last = job["attempt_history"][-1]
        if last.get("finished_at") is None:
            open_attempt = last
    exit_code = _matrix_summary_exit_code(
        run_id,
        attempt_id=str(
            job.get("current_attempt_id") or (open_attempt or {}).get("attempt_id") or ""
        )
        or None,
        backlog_job_id=str(job.get("job_id") or "") or None,
        attempt_started_at=str(
            (open_attempt or {}).get("started_at") or job.get("started_at") or ""
        )
        or None,
    )
    if exit_code is None:
        return False
    _apply_post_run_job_state(job, exit_code)
    return True


def _recover_running_job_state(job: dict[str, Any]) -> None:
    """phase=starting sem PID — tenta reatar a subprocesso ou marca interrupção."""
    if job.get("execution_state") != "running":
        return
    j_host = str(job.get("host") or "")
    if j_host and j_host != _hostname():
        return
    pid = job.get("pid")
    if pid and _pid_alive(int(pid)):
        if _cmdline_matches_job(_proc_cmdline(int(pid)), job):
            return
        job["pid"] = None
    recovered = _find_collect_matrix_pid_for_job(job)
    if recovered:
        job["pid"] = recovered
        if job.get("attempt_history"):
            last = job["attempt_history"][-1]
            if last.get("phase") == "starting":
                last["phase"] = "running"
                last["recovered_pid"] = recovered
        return
    if _finalize_running_job_from_evidence(job):
        return
    job["execution_state"] = "interrupted"
    job["operational_disposition"] = "needs_retry"
    job["pid"] = None
    job["updated_at"] = _now_iso()
    if job.get("attempt_history"):
        last = job["attempt_history"][-1]
        if last.get("finished_at") is None and last.get("phase") in {"starting", "running"}:
            orphan_phase = "orphan_starting" if last.get("phase") == "starting" else "orphan_running"
            _complete_open_attempt_record(
                job,
                finished_at=job["updated_at"],
                exit_code=None,
                phase=orphan_phase,
            )


def _campaign_effective_until() -> date:
    return campaign_effective_until(today=_today())


def clip_window_to_campaign(since: str, until: str) -> tuple[str, str] | None:
    try:
        s, u = date.fromisoformat(since[:10]), date.fromisoformat(until[:10])
    except ValueError:
        return None
    eff_end = _campaign_effective_until()
    c0 = max(s, _CAMPAIGN_SINCE)
    c1 = min(u, eff_end)
    if c0 > c1:
        return None
    return c0.isoformat(), c1.isoformat()


def _quarter_label(year: int, month: int) -> str:
    return f"{year}-Q{(month - 1) // 3 + 1}"


def _quarter_bounds(year: int, quarter: int) -> tuple[str, str]:
    start_month = (quarter - 1) * 3 + 1
    end_month = start_month + 2
    start = date(year, start_month, 1)
    end = date(year, end_month, monthrange(year, end_month)[1])
    clipped = clip_window_to_campaign(start.isoformat(), end.isoformat())
    if not clipped:
        return start.isoformat(), end.isoformat()
    return clipped


def _default_backlog_path() -> Path:
    return _OPERATIONAL


def logical_csv_record_count(run_id: str, source: str) -> int | None:
    path = resolve_run_csv(campaign_id=_CAMPAIGN_ID, run_id=run_id, source=source)
    if not path.is_file():
        return None
    try:
        return len(read_csv(path))
    except (csv.Error, UnicodeDecodeError, OSError):
        return None


def apply_max_attempt_disposition(job: dict[str, Any]) -> None:
    """Após esgotar tentativas, classificar para recuperação direcionada."""
    attempts = int(job.get("attempts") or 0)
    if attempts < _MAX_ATTEMPTS_PER_JOB:
        return
    cov = str(job.get("coverage_state") or "")
    disp = str(job.get("operational_disposition") or "")
    if cov == COVERAGE_RECOVERY_INCOMPLETE or disp == "needs_recovery":
        job["operational_disposition"] = "needs_discovery_diagnosis"
        job["recovery_exhausted"] = True
        job.setdefault("recovery_diagnosis_note", _RECOVERY_EXHAUSTED_NOTE)
    elif not coverage_state_blocks_requeue(cov, operational_disposition=disp) and disp in {
        "needs_retry",
        "needs_recovery",
        "awaiting_validation",
    }:
        job["operational_disposition"] = "needs_discovery_diagnosis"
        job["recovery_exhausted"] = True


def assess_run_coverage(
    *,
    run_id: str,
    source: str,
    since: str,
    until: str,
    exit_code: int | None,
    cells_expected: int | None = None,
) -> dict[str, str]:
    """Separa execução de cobertura com base em evidências da run."""
    reports = PROJECT_ROOT / f"outputs/campaigns/{_CAMPAIGN_ID}/scrape/{run_id}"
    summary_path = reports / "matrix_summary.json"
    manifest = (
        PROJECT_ROOT
        / f"data/campaigns/{_CAMPAIGN_ID}/scrapers/runs/{run_id}/run_manifest.json"
    )

    if exit_code is not None and exit_code != 0:
        return {
            "coverage_state": "evidence_missing",
            "operational_disposition": "needs_retry" if exit_code in {2, 3} else "blocked",
        }
    if not summary_path.is_file() or not manifest.is_file():
        return {
            "coverage_state": "evidence_missing",
            "operational_disposition": "awaiting_validation",
        }

    try:
        summary = json.loads(summary_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {
            "coverage_state": "evidence_missing",
            "operational_disposition": "awaiting_validation",
        }

    try:
        manifest_data = json.loads(manifest.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {
            "coverage_state": "evidence_missing",
            "operational_disposition": "awaiting_validation",
        }
    if not isinstance(manifest_data, dict):
        return {
            "coverage_state": "evidence_missing",
            "operational_disposition": "awaiting_validation",
        }
    manifest_err = validate_run_manifest(manifest_data, campaign_id=_CAMPAIGN_ID, run_id=run_id)
    if manifest_err:
        return {
            "coverage_state": "evidence_missing",
            "operational_disposition": "awaiting_validation",
        }

    all_entries = [e for e in summary.get("entries") or [] if isinstance(e, dict)]
    entries = filter_entries_for_job(
        all_entries, source=source, since=since, until=until
    )
    if not entries:
        return {
            "coverage_state": "evidence_missing",
            "operational_disposition": "awaiting_validation",
        }

    op = summary.get("operational") or {}
    op_state = str(op.get("state") or "").strip()
    expected = cells_expected or month_window_count(since, until)
    from modules.scrapers.campaign.csv_run_audit import audit_csv_file, resolve_run_csv

    csv_path = resolve_run_csv(campaign_id=_CAMPAIGN_ID, run_id=run_id, source=source)
    audit = audit_csv_file(csv_path, window_since=since, window_until=until)
    csv_error = audit.get("error")
    persisted: int | None
    if not csv_path.is_file():
        persisted = None
    elif csv_error:
        persisted = None
    else:
        persisted = int(audit.get("logical_records") or 0)

    cov = consolidate_quarter_job_coverage(
        entries,
        cells_expected=expected,
        csv_persisted_in_window=persisted,
    )
    if expected and len(entries) < expected and cov == "complete_for_defined_routes":
        cov = "partial_window_coverage"
    if op_state and op_state == cov:
        pass
    elif not op_state and cov == "evidence_missing":
        cov = consolidate_quarter_job_coverage(
            entries,
            cells_expected=expected,
            csv_persisted_in_window=persisted,
        )

    disp = disposition_for_coverage(cov)
    return {"coverage_state": cov, "operational_disposition": disp}


def _normalize_job(raw: dict[str, Any]) -> dict[str, Any]:
    job = dict(raw)
    if "execution_state" not in job and "state" in job:
        legacy = str(job.get("state") or "")
        if legacy == "completed":
            job["execution_state"] = "exited"
        elif legacy == "running":
            job["execution_state"] = "running"
        elif legacy in {"failed_retryable", "interrupted"}:
            job["execution_state"] = "failed" if legacy == "failed_retryable" else "interrupted"
        elif legacy == "failed_permanent":
            job["execution_state"] = "failed"
        else:
            job["execution_state"] = legacy if legacy in {"queued", "cancelled"} else "queued"
    job.setdefault("coverage_state", "pending")
    job.setdefault("operational_disposition", "needs_retry")
    job.setdefault("attempt_history", [])
    if job.get("since") and job.get("until"):
        job["cells_targeted"] = month_window_count(str(job["since"]), str(job["until"]))
    if job.get("run_id") and job["execution_state"] == "exited" and job.get("coverage_state") == "pending":
        cov = assess_run_coverage(
            run_id=str(job["run_id"]),
            source=str(job["source"]),
            since=str(job["since"]),
            until=str(job["until"]),
            exit_code=job.get("exit_code"),
            cells_expected=int(job.get("cells_targeted") or 0) or None,
        )
        job.update(cov)
    pri = int(job.get("priority", 100))
    src_pri = _SOURCE_PRIORITY.get(str(job.get("source")), 80)
    job["sort_key"] = (pri, src_pri, str(job.get("source")))
    return job


def _load_backlog(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {"schema_version": "historical_collection_backlog_v2", "jobs": []}
    data = json.loads(path.read_text(encoding="utf-8"))
    jobs = [_normalize_job(j) for j in data.get("jobs") or []]
    data["jobs"] = jobs
    _backfill_backlog_identity(data)
    return data


def _validate_backlog(data: dict[str, Any]) -> list[str]:
    errs: list[str] = []
    if "jobs" not in data or not isinstance(data["jobs"], list):
        errs.append("jobs ausente ou inválido")
    return errs


def atomic_save_backlog(path: Path, data: dict[str, Any], *, backup: bool = True) -> None:
    errs = _validate_backlog(data)
    if errs:
        raise ValueError(f"backlog inválido: {errs}")
    path.parent.mkdir(parents=True, exist_ok=True)
    if backup and path.is_file():
        bak = path.with_suffix(path.suffix + ".bak")
        shutil.copy2(path, bak)
    tmp = path.with_name(f"{path.name}.{uuid.uuid4().hex}.tmp")
    payload = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    tmp.write_text(payload, encoding="utf-8")
    tmp.replace(path)


@contextmanager
def backlog_supervisor_lock(*, expected_host: str | None = None) -> Iterator[dict[str, Any]]:
    _LOCK.parent.mkdir(parents=True, exist_ok=True)
    host = expected_host or _hostname()
    meta: dict[str, Any] = {
        "host": host,
        "pid": os.getpid(),
        "lock_token": uuid.uuid4().hex,
        "started_at": _now_iso(),
    }
    fd: int | None = None
    try:
        fd = os.open(_LOCK, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            fd = None
            handle.write(json.dumps(meta, indent=2))
    except OSError as exc:
        if fd is not None:
            os.close(fd)
        if exc.errno != errno.EEXIST:
            raise
        try:
            existing = json.loads(_LOCK.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            raise RuntimeError("backlog lock corrompido") from exc
        ex_host = str(existing.get("host") or "")
        ex_pid = int(existing.get("pid") or 0)
        if ex_host and ex_host != host:
            raise RuntimeError(f"backlog lock em outro host: {ex_host}") from exc
        if ex_host == host and ex_pid and _pid_alive(ex_pid):
            raise RuntimeError(f"backlog lock ativo: host={ex_host} pid={ex_pid}") from exc
        if ex_host == host and ex_pid and not _pid_alive(ex_pid):
            survivors = _alive_collect_matrix_any()
            if survivors:
                raise RuntimeError(
                    "collect_matrix ativo sem supervisor de fila "
                    f"(pids={survivors}); aguarde conclusão antes de novo run"
                ) from exc
            _LOCK.unlink(missing_ok=True)
            fd = os.open(_LOCK, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(json.dumps(meta, indent=2))
        else:
            raise RuntimeError("backlog lock órfão ou concorrente; resolva manualmente") from exc
    try:
        yield meta
    finally:
        if _LOCK.is_file():
            try:
                cur = json.loads(_LOCK.read_text(encoding="utf-8"))
                if cur.get("lock_token") == meta.get("lock_token"):
                    _LOCK.unlink(missing_ok=True)
            except (json.JSONDecodeError, OSError):
                pass


def merge_generate_jobs(
    existing: dict[str, Any],
    new_payload: dict[str, Any],
) -> dict[str, Any]:
    round_now = str(new_payload.get("collection_round") or "")
    for job in new_payload.get("jobs") or []:
        for key in _JOB_IDENTITY_KEYS:
            if new_payload.get(key) and not job.get(key):
                job[key] = new_payload[key]
    by_id = {str(j["job_id"]): j for j in existing.get("jobs") or []}
    for job in new_payload.get("jobs") or []:
        jid = str(job["job_id"])
        if jid in by_id:
            old = by_id[jid]
            if old.get("execution_state") == "running":
                continue
            prior_identity = {key: old.get(key) for key in _JOB_IDENTITY_KEYS}
            cr_old = str(prior_identity.get("collection_round") or "")
            for key in _JOB_IDENTITY_KEYS:
                if old.get(key):
                    continue
                src = job.get(key) or new_payload.get(key)
                if src:
                    old[key] = src
            new_until = str(job.get("until") or old.get("until") or "")
            old_until = str(old.get("until") or "")
            window_extended = False
            try:
                if new_until and old_until and date.fromisoformat(new_until[:10]) > date.fromisoformat(
                    old_until[:10]
                ):
                    window_extended = True
                    old["until"] = new_until[:10]
            except ValueError:
                window_extended = False
            if old.get("coverage_state") in {"complete_for_defined_routes"}:
                if window_extended:
                    old["operational_disposition"] = "needs_retry"
                    old["coverage_state"] = "partial_window_coverage"
                    continue
                if round_now and cr_old == round_now:
                    old["operational_disposition"] = "terminal_for_current_scope"
                    continue
                if round_now and cr_old != round_now:
                    old["operational_disposition"] = "needs_retry"
            for k in ("priority", "cells_targeted", "cell_states_before", "matrix_hash"):
                if k in job:
                    old[k] = job[k]
        else:
            by_id[jid] = _normalize_job(job)
    merged_jobs = sorted(by_id.values(), key=lambda j: j.get("sort_key", (999, 999, "")))
    merged: dict[str, Any] = {
        "schema_version": "historical_collection_backlog_v2",
        "updated_at": _now_iso(),
        "matrix_hash": new_payload.get("matrix_hash"),
        "jobs": merged_jobs,
    }
    for key in _JOB_IDENTITY_KEYS:
        if new_payload.get(key) is not None:
            merged[key] = new_payload[key]
    return merged


def generate_jobs(
    *,
    year: int | None,
    quarters: list[int] | None,
    sources: set[str] | None,
    priority_quarters: list[str],
    collection_round: str | None = None,
) -> dict[str, Any]:
    man = load_execution_manifest()
    cr = collection_round or manifest_collection_round(man)
    identity = _execution_identity(man)
    matrix = build_matrix(collection_round=cr)
    cells = matrix.get("cells") or []
    groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for cell in cells:
        if cell.get("future_period"):
            continue
        src = str(cell.get("source") or "")
        if sources and src not in sources:
            continue
        y = int(cell.get("year") or 0)
        m = int(cell.get("month") or 0)
        if year is not None and y != year:
            continue
        ql = _quarter_label(y, m)
        if quarters is not None:
            qn = int(ql.split("-Q")[1])
            if qn not in quarters:
                continue
        state = str(cell.get("consolidated_state") or "")
        if state not in _STATES_NEED_WORK:
            continue
        groups.setdefault((src, ql), []).append(cell)

    jobs: list[dict[str, Any]] = []
    for (src, ql), group in sorted(groups.items()):
        y = int(ql.split("-")[0])
        qn = int(ql.split("Q")[1])
        since, until = _quarter_bounds(y, qn)
        if not clip_window_to_campaign(since, until):
            continue
        stamp = datetime.now(_TZ).strftime("%Y%m%d")
        run_id = f"wave_b_backlog_{src}_{ql.lower().replace('-', '')}_{stamp}"
        pri = priority_quarters.index(ql) if ql in priority_quarters else 100
        src_pri = _SOURCE_PRIORITY.get(src, 80)
        jobs.append(
            {
                "job_id": f"{src}::{ql}",
                "campaign_id": _CAMPAIGN_ID,
                "collection_round": identity["collection_round"],
                "campaign_revision": identity["campaign_revision"],
                "execution_manifest": identity["execution_manifest"],
                "execution_manifest_sha256": identity["execution_manifest_sha256"],
                "effective_until": identity["effective_until"],
                "source": src,
                "interval_label": ql,
                "since": since,
                "until": until,
                "run_id": run_id,
                "config": "configs/campaigns/sabesp_expansao_2026/campaign.yaml",
                "exit_mode": "lenient",
                "purpose": "journalistic_provisional"
                if src in _JOURNALISTIC
                else "institutional_provisional",
                "priority": pri,
                "execution_state": "queued",
                "coverage_state": "pending",
                "operational_disposition": "needs_retry",
                "attempts": 0,
                "cells_targeted": len(group),
                "cell_states_before": sorted({c.get("consolidated_state") for c in group}),
                "attempt_history": [],
                "sort_key": (pri, src_pri, src),
            }
        )
    jobs.sort(key=lambda j: j.get("sort_key", (999, 999, "")))
    return {
        "schema_version": "historical_collection_backlog_v2",
        "generated_at": _now_iso(),
        "matrix_hash": matrix.get("matrix_cells_content_sha256"),
        **identity,
        "jobs": jobs,
    }


def _campaign_site_ids() -> tuple[str, ...]:
    raw = yaml.safe_load(_CAMPAIGN_YAML.read_text(encoding="utf-8"))
    sites = raw.get("sites") or []
    return tuple(str(s) for s in sites)


def generate_full_recollection_jobs(
    *,
    collection_round: str,
    campaign_revision: str,
    sources: set[str] | None,
    run_stamp: str | None = None,
) -> dict[str, Any]:
    """Gera jobs trimestrais para toda a janela da campanha, independente da matriz B.9."""
    stamp = run_stamp or datetime.now(_TZ).strftime("%Y%m%d")
    end = _campaign_effective_until()
    start_year, end_year = _CAMPAIGN_SINCE.year, end.year
    site_ids = _campaign_site_ids()
    jobs: list[dict[str, Any]] = []
    for year in range(start_year, end_year + 1):
        for qn in range(1, 5):
            since, until = _quarter_bounds(year, qn)
            clipped = clip_window_to_campaign(since, until)
            if not clipped:
                continue
            since, until = clipped
            ql = f"{year}-Q{qn}"
            for src in site_ids:
                if sources and src not in sources:
                    continue
                run_id = f"wave_cand_{collection_round}_{src}_{ql.lower().replace('-', '')}_{stamp}"
                n_cells = month_window_count(since, until)
                pri = _SOURCE_PRIORITY.get(src, 80)
                jobs.append(
                    {
                        "job_id": f"{src}::{ql}::{collection_round}",
                        "campaign_id": _CAMPAIGN_ID,
                        "collection_round": collection_round,
                        "campaign_revision": campaign_revision,
                        "source": src,
                        "interval_label": ql,
                        "since": since,
                        "until": until,
                        "run_id": run_id,
                        "config": "configs/campaigns/sabesp_expansao_2026/campaign.yaml",
                        "exit_mode": "lenient",
                        "purpose": "journalistic_provisional"
                        if src in _JOURNALISTIC
                        else "institutional_provisional",
                        "priority": pri,
                        "execution_state": "queued",
                        "coverage_state": "pending",
                        "operational_disposition": "needs_retry",
                        "attempts": 0,
                        "cells_targeted": n_cells,
                        "cell_states_before": ["full_recollection_planned"],
                        "attempt_history": [],
                        "sort_key": (year * 10 + qn, pri, src),
                    }
                )
    jobs.sort(key=lambda j: j.get("sort_key", (9999, 999, "")))
    return {
        "schema_version": "historical_collection_backlog_v2",
        "generated_at": _now_iso(),
        "collection_round": collection_round,
        "campaign_revision": campaign_revision,
        "effective_until": end.isoformat(),
        "matrix_hash": None,
        "jobs": jobs,
    }


def _job_config_sha256(job: Mapping[str, Any]) -> str:
    cfg_path = PROJECT_ROOT / str(job["config"])
    campaign = load_campaign(cfg_path)
    defaults = campaign.run_defaults
    scrapers_yaml = PROJECT_ROOT / str(
        defaults.get("scrapers_config", "configs/scrapers_expansion.yaml")
    )
    return campaign_fingerprint(campaign=campaign, scrapers_config=scrapers_yaml)


def _job_run_root(job: Mapping[str, Any]) -> Path:
    return (
        PROJECT_ROOT
        / f"data/campaigns/{_CAMPAIGN_ID}/scrapers/runs/{job['run_id']}"
    )


def _fork_successor_run(
    job: dict[str, Any],
    *,
    prior_config_sha256: str | None,
    config_sha256: str,
    reason: str,
) -> None:
    old_run_id = str(job["run_id"])
    stamp = datetime.now(_TZ).strftime("%Y%m%d")
    new_run_id = f"{old_run_id}_succ_b14_{stamp}"
    runs_parent = _job_run_root(job).parent
    while (runs_parent / new_run_id).exists():
        new_run_id = f"{old_run_id}_succ_{uuid.uuid4().hex[:8]}"
    job.setdefault("run_lineage", []).append(
        {
            "predecessor_run_id": old_run_id,
            "successor_run_id": new_run_id,
            "reason": reason,
            "prior_config_sha256": prior_config_sha256,
            "config_sha256": config_sha256,
            "forked_at": _now_iso(),
        }
    )
    job["run_id"] = new_run_id
    job["campaign_revision"] = _B14_REVISION
    job["operational_disposition"] = "needs_retry"
    job["execution_state"] = "queued"


def _carry_config_sha_via_attestation(
    job: dict[str, Any],
    run_root: Path,
    *,
    prior_sha: str,
    config_sha: str,
) -> bool:
    """Mudança de config atestada que não toca a fonte do job: mantém o run, registra no manifesto."""
    from modules.scrapers.campaign.config_compat import attested_compatible

    chain = attested_compatible(prior_sha, config_sha, str(job.get("source") or ""))
    if not chain:
        return False
    path = run_root / "run_manifest.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    if not isinstance(data, dict):
        return False
    prior_manifest_sha = hashlib.sha256(path.read_bytes()).hexdigest()
    data["config_sha256"] = config_sha
    history = data.get("manifest_patch_attestations")
    if not isinstance(history, list):
        history = []
    history.append(
        {
            "patched_at": _now_iso(),
            "prior_manifest_sha256": prior_manifest_sha,
            "fields_changed": {"config_sha256": {"from": prior_sha, "to": config_sha}},
            "config_compat_attestations": chain,
            "source": "config_compat_attestation",
        }
    )
    data["manifest_patch_attestations"] = history[-20:]
    tmp = path.with_name(f"{path.name}.{uuid.uuid4().hex}.tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    tmp.replace(path)
    job.setdefault("config_compat_carry", []).append(
        {"from": prior_sha, "to": config_sha, "attestations": chain, "at": _now_iso()}
    )
    return True


def prepare_job_run_identity(job: dict[str, Any]) -> str | None:
    """Alinha run_id à config atual; retorna código de bloqueio terminal, se houver."""
    config_sha = _job_config_sha256(job)
    run_root = _job_run_root(job)
    status, manifest = probe_run_manifest(run_root)
    if status == "corrupt":
        job["operational_disposition"] = "manifest_corrupt"
        job["execution_state"] = "failed"
        return "manifest_corrupt"
    if status == "missing_with_artifacts":
        job["operational_disposition"] = "manifest_missing_with_artifacts"
        job["execution_state"] = "failed"
        return "manifest_missing_with_artifacts"
    if status == "valid" and manifest and str(manifest.get("config_sha256") or "") != config_sha:
        if _carry_config_sha_via_attestation(
            job, run_root, prior_sha=str(manifest.get("config_sha256") or ""), config_sha=config_sha
        ):
            return None
        _fork_successor_run(
            job,
            prior_config_sha256=str(manifest.get("config_sha256") or "") or None,
            config_sha256=config_sha,
            reason="config_sha256_incompatible",
        )
        return None
    cov = str(job.get("coverage_state") or "")
    exec_state = str(job.get("execution_state") or "")
    rev = str(job.get("campaign_revision") or "")
    if cov != "complete_for_defined_routes" and exec_state in {
        "queued",
        "failed",
        "interrupted",
    }:
        if rev in _LEGACY_CAMPAIGN_REVISIONS:
            job["campaign_revision"] = _B14_REVISION
    return None


def _backfill_run_manifest_from_job(job: dict[str, Any]) -> bool:
    if not _manifest_identity_backfill_allowed(job):
        return False
    run_root = _job_run_root(job)
    return patch_run_manifest_fields(
        run_root,
        collection_round=str(job.get("collection_round") or "") or None,
        campaign_revision=str(job.get("campaign_revision") or "") or None,
        backlog_job_id=str(job.get("job_id") or "") or None,
    )


def _attempt_log_path(run_id: str, attempt: int) -> Path:
    return (
        PROJECT_ROOT
        / f"outputs/campaigns/{_CAMPAIGN_ID}/scrape/backlog_logs/{run_id}_attempt_{attempt:03d}.log"
    )


def job_pass_kind(job: Mapping[str, Any]) -> str:
    """``first_pass`` = sem tentativa; ``recovery`` = período já trabalhado."""
    if int(job.get("attempts") or 0) <= 0:
        return "first_pass"
    return "recovery"


def job_targets_not_executed(job: Mapping[str, Any]) -> bool:
    """Verdadeiro quando o lote inclui células ``not_executed`` na matriz B.39."""
    states = job.get("cell_states_before") or []
    return "not_executed" in states


def _parse_source_caps(raw: str | None) -> dict[str, int]:
    caps: dict[str, int] = {}
    if not raw:
        return caps
    for chunk in str(raw).split(","):
        piece = chunk.strip()
        if not piece:
            continue
        if ":" not in piece:
            raise ValueError(f"source_caps inválido (esperado fonte:limite): {piece!r}")
        src, lim = piece.split(":", 1)
        src = src.strip()
        if not src:
            raise ValueError(f"source_caps com fonte vazia: {piece!r}")
        lim_s = lim.strip()
        if not lim_s.isdigit():
            raise ValueError(f"source_caps limite não inteiro para {src}: {lim_s!r}")
        val = int(lim_s)
        if val < 1:
            raise ValueError(f"source_caps limite deve ser >= 1 para {src}: {val}")
        if src in caps:
            raise ValueError(f"source_caps fonte duplicada: {src}")
        caps[src] = val
    return caps


def balance_jobs_across_sources(
    ordered: list[dict[str, Any]],
    *,
    max_jobs: int,
    source_caps: dict[str, int] | None = None,
) -> list[dict[str, Any]]:
    """Round-robin entre fontes — evita lotes first_pass monofonte (B.25)."""
    if max_jobs <= 1 or len(ordered) <= 1:
        return ordered[:max_jobs]
    by_source: dict[str, list[dict[str, Any]]] = {}
    source_order: list[str] = []
    for job in ordered:
        src = str(job.get("source") or "")
        if src not in by_source:
            source_order.append(src)
            by_source[src] = []
        by_source[src].append(job)
    caps = source_caps or {}
    picked: list[dict[str, Any]] = []
    counts: Counter[str] = Counter()
    while len(picked) < max_jobs:
        progressed = False
        for src in source_order:
            if len(picked) >= max_jobs:
                break
            limit = caps.get(src, max_jobs)
            if counts[src] >= limit:
                continue
            queue = by_source.get(src) or []
            if not queue:
                continue
            picked.append(queue.pop(0))
            counts[src] += 1
            progressed = True
        if not progressed:
            break
    return picked


def order_jobs_for_run(
    jobs: list[dict[str, Any]],
    *,
    pass_mode: str = "first_pass",
) -> list[dict[str, Any]]:
    exit_counts: Counter[str] = Counter()
    for j in jobs:
        if str(j.get("execution_state") or "") == "exited":
            exit_counts[str(j.get("source") or "")] += 1

    def _tier(j: dict[str, Any]) -> int:
        kind = job_pass_kind(j)
        if pass_mode == "not_executed":
            if not job_targets_not_executed(j) or kind != "first_pass":
                return 2
            return 0
        if pass_mode == "recovery":
            return 0 if kind == "recovery" else 1
        if pass_mode == "first_pass":
            return 0 if kind == "first_pass" else 1
        return 0 if kind == "first_pass" else 1

    def _run_order(j: dict[str, Any]) -> tuple[Any, ...]:
        sk = j.get("sort_key", (999, 999, ""))
        quarter = sk[0] if sk else 999
        src = str(j.get("source") or "")
        return (_tier(j), quarter, exit_counts.get(src, 0), sk[1] if len(sk) > 1 else 999, src)

    ordered = sorted(jobs, key=_run_order)
    return ordered


def select_runnable_jobs(
    jobs: list[dict[str, Any]],
    *,
    sources: set[str] | None,
    job_ids: set[str] | None,
    interval_label: str | None,
    pass_mode: str,
) -> list[dict[str, Any]]:
    def _job_runnable(j: dict[str, Any]) -> bool:
        src = str(j.get("source") or "")
        if src and source_is_suspended(src):
            return False
        if job_ids and str(j.get("job_id") or "") not in job_ids:
            return False
        if interval_label and str(j.get("interval_label") or "") != interval_label:
            return False
        if j.get("operational_disposition") in {
            "manifest_corrupt",
            "manifest_missing_with_artifacts",
            "config_incompatible_blocked",
        }:
            return False
        if int(j.get("attempts") or 0) >= _MAX_ATTEMPTS_PER_JOB:
            return False
        if sources and str(j.get("source")) not in sources:
            return False
        if coverage_state_blocks_requeue(
            str(j.get("coverage_state") or ""),
            operational_disposition=str(j.get("operational_disposition") or ""),
        ):
            return False
        if j.get("operational_disposition") in {
            "needs_discovery_diagnosis",
            "blocked_external",
        }:
            return False
        kind = job_pass_kind(j)
        if pass_mode == "not_executed":
            if not job_targets_not_executed(j) or kind != "first_pass":
                return False
        elif pass_mode == "first_pass" and kind != "first_pass":
            return False
        elif pass_mode == "recovery" and kind != "recovery":
            return False
        state = str(j.get("execution_state") or "")
        if state in {"queued", "failed", "interrupted"}:
            return True
        if state == "exited":
            return j.get("operational_disposition") != "terminal_for_current_scope"
        return False

    runnable = [j for j in jobs if _job_runnable(j)]
    return order_jobs_for_run(runnable, pass_mode=pass_mode if pass_mode != "any" else "any")


def run_jobs(
    *,
    backlog_path: Path,
    max_jobs: int,
    dry_run: bool,
    sources: set[str] | None,
    job_ids: set[str] | None = None,
    interval_label: str | None = None,
    pass_mode: str = "first_pass",
    balance_sources: bool = False,
    source_caps: dict[str, int] | None = None,
) -> int:
    try:
        assert_source_policy_readable()
    except SourcePolicyError as exc:
        print(json.dumps({"error": "source_policy", "message": str(exc)}, indent=2))
        return 3
    with backlog_supervisor_lock():
        data = _load_backlog(backlog_path)
        jobs: list[dict[str, Any]] = data.get("jobs") or []

        recovery_dirty = False
        for j in jobs:
            if j.get("execution_state") != "running":
                continue
            j_host = str(j.get("host") or "")
            if j_host and j_host != _hostname():
                continue
            before = (j.get("execution_state"), j.get("pid"), j.get("operational_disposition"))
            _recover_running_job_state(j)
            after = (j.get("execution_state"), j.get("pid"), j.get("operational_disposition"))
            if before != after:
                recovery_dirty = True
        if recovery_dirty and not dry_run:
            atomic_save_backlog(backlog_path, data)

        if not dry_run:
            for j in jobs:
                if j.get("execution_state") != "running":
                    continue
                j_host = str(j.get("host") or "")
                if j_host and j_host != _hostname():
                    continue
                pid = j.get("pid")
                if pid and _pid_alive(int(pid)):
                    print(
                        json.dumps(
                            {
                                "blocked": "job_already_running",
                                "job_id": j.get("job_id"),
                                "pid": pid,
                                "run_id": j.get("run_id"),
                            },
                            indent=2,
                        )
                    )
                    return 0

        runnable = select_runnable_jobs(
            jobs,
            sources=sources,
            job_ids=job_ids,
            interval_label=interval_label,
            pass_mode=pass_mode,
        )
        if balance_sources and max_jobs > 1:
            runnable = balance_jobs_across_sources(
                runnable, max_jobs=max_jobs, source_caps=source_caps
            )

        started = 0
        for job in runnable:
            src_now = str(job.get("source") or "")
            if src_now and source_is_suspended(src_now):
                continue
            if stop_after_batch_requested():
                print(
                    json.dumps(
                        {
                            "honored": "stop_after_batch",
                            "path": str(_STOP_AFTER_BATCH),
                            "skipped_remaining": max(0, len(runnable) - started),
                        },
                        indent=2,
                    )
                )
                break
            if started >= max_jobs:
                break
            cmd = [
                str(PROJECT_ROOT / "venv/bin/python"),
                "-m",
                "modules.scrapers.cli.collect_matrix",
                "--config",
                job["config"],
                "--run-id",
                job["run_id"],
                "--site",
                job["source"],
                "--since",
                job["since"],
                "--until",
                job["until"],
                "--exit-mode",
                job.get("exit_mode", "lenient"),
            ]
            if job.get("collection_round"):
                cmd.extend(["--collection-round", str(job["collection_round"])])
            if job.get("campaign_revision"):
                cmd.extend(["--campaign-revision", str(job["campaign_revision"])])
            if job.get("job_id"):
                cmd.extend(["--backlog-job-id", str(job["job_id"])])
            if job.get("purpose"):
                cmd.extend(["--run-purpose", str(job["purpose"])])
            blocked = prepare_job_run_identity(job)
            if blocked:
                job["updated_at"] = _now_iso()
                if not dry_run:
                    atomic_save_backlog(backlog_path, data)
                continue

            cmd[cmd.index("--run-id") + 1] = str(job["run_id"])
            if job.get("campaign_revision"):
                try:
                    rev_i = cmd.index("--campaign-revision")
                    cmd[rev_i + 1] = str(job["campaign_revision"])
                except ValueError:
                    cmd.extend(["--campaign-revision", str(job["campaign_revision"])])

            if dry_run:
                print("DRY-RUN", " ".join(cmd))
                started += 1
                continue

            attempt = int(job.get("attempts") or 0) + 1
            attempt_id = f"{job['job_id']}::{attempt}::{uuid.uuid4().hex[:8]}"
            cmd.extend(["--collection-attempt-id", attempt_id])
            log_path = _attempt_log_path(str(job["run_id"]), attempt)
            log_path.parent.mkdir(parents=True, exist_ok=True)
            job["attempts"] = attempt
            job["execution_state"] = "running"
            job["started_at"] = _now_iso()
            job["pid"] = None
            job["host"] = _hostname()
            job["current_attempt_id"] = attempt_id
            job["log"] = log_path.relative_to(PROJECT_ROOT).as_posix()
            job["attempt_history"].append(
                {
                    "attempt_id": attempt_id,
                    "run_id": job["run_id"],
                    "started_at": job.get("started_at"),
                    "finished_at": None,
                    "exit_code": None,
                    "log": job.get("log"),
                    "phase": "starting",
                }
            )
            atomic_save_backlog(backlog_path, data)

            with log_path.open("wb") as logf:
                env = os.environ.copy()
                env["PYTHONPYCACHEPREFIX"] = env.get("PYTHONPYCACHEPREFIX", "/tmp/fsl-pyc")
                proc = subprocess.Popen(
                    cmd,
                    cwd=str(PROJECT_ROOT),
                    stdout=logf,
                    stderr=subprocess.STDOUT,
                    start_new_session=True,
                    env=env,
                )
            job["pid"] = proc.pid
            atomic_save_backlog(backlog_path, data)

            proc.wait()
            exit_code = proc.returncode
            config_forked = False
            if exit_code == _EXIT_CONFIG_INCOMPATIBLE:
                job["attempts"] = max(0, int(job.get("attempts") or 1) - 1)
                prepare_job_run_identity(job)
                config_forked = True
                job["execution_state"] = "queued"
                job["operational_disposition"] = "needs_retry"
            job["exit_code"] = exit_code
            job["finished_at"] = _now_iso()
            job["pid"] = None
            if not config_forked:
                job["execution_state"] = "exited" if exit_code == 0 else "failed"
            if not config_forked:
                cov = assess_run_coverage(
                    run_id=str(job["run_id"]),
                    source=str(job["source"]),
                    since=str(job["since"]),
                    until=str(job["until"]),
                    exit_code=exit_code,
                    cells_expected=int(job.get("cells_targeted") or 0) or None,
                )
                job.update(cov)
            if config_forked:
                pass
            elif exit_code != 0 and attempt < _MAX_ATTEMPTS_PER_JOB:
                job["operational_disposition"] = "needs_retry"
                job["execution_state"] = "queued"
            elif (
                not coverage_state_blocks_requeue(
                    str(job.get("coverage_state") or ""),
                    operational_disposition=str(job.get("operational_disposition") or ""),
                )
                and attempt < _MAX_ATTEMPTS_PER_JOB
            ):
                job["operational_disposition"] = job.get("operational_disposition") or "needs_retry"
                job["execution_state"] = "queued"
            else:
                apply_max_attempt_disposition(job)
            if job["attempt_history"] and job["attempt_history"][-1].get("attempt_id") == attempt_id:
                job["attempt_history"][-1].update(
                    {
                        "finished_at": job.get("finished_at"),
                        "exit_code": exit_code,
                        "coverage_state": job.get("coverage_state"),
                        "operational_disposition": job.get("operational_disposition"),
                        "phase": "finished",
                    }
                )
            else:
                job["attempt_history"].append(
                    {
                        "attempt_id": attempt_id,
                        "run_id": job["run_id"],
                        "started_at": job.get("started_at"),
                        "finished_at": job.get("finished_at"),
                        "exit_code": exit_code,
                        "log": job.get("log"),
                        "coverage_state": job.get("coverage_state"),
                        "operational_disposition": job.get("operational_disposition"),
                        "phase": "finished",
                    }
                )
            job["updated_at"] = _now_iso()
            atomic_save_backlog(backlog_path, data)
            started += 1

        summary = _status_counts(jobs)
        print(json.dumps({"started": started, "states": summary}, indent=2))
    return 0


def _status_counts(jobs: list[dict[str, Any]]) -> dict[str, Any]:
    by_exec: dict[str, int] = {}
    by_cov: dict[str, int] = {}
    for j in jobs:
        e = str(j.get("execution_state") or "unknown")
        c = str(j.get("coverage_state") or "unknown")
        by_exec[e] = by_exec.get(e, 0) + 1
        by_cov[c] = by_cov.get(c, 0) + 1
    return {"execution": by_exec, "coverage": by_cov}


def reconcile_jobs(backlog_path: Path) -> int:
    with backlog_supervisor_lock():
        return _reconcile_jobs_unlocked(backlog_path)


def _reconcile_jobs_unlocked(backlog_path: Path) -> int:
    data = _load_backlog(backlog_path)
    recovery_dirty = False
    for job in data.get("jobs") or []:
        if job.get("execution_state") != "running":
            continue
        j_host = str(job.get("host") or "")
        if j_host and j_host != _hostname():
            continue
        before = (job.get("execution_state"), job.get("pid"), job.get("coverage_state"))
        _recover_running_job_state(job)
        after = (job.get("execution_state"), job.get("pid"), job.get("coverage_state"))
        if before != after:
            recovery_dirty = True
    if recovery_dirty:
        atomic_save_backlog(backlog_path, data)
    for job in data.get("jobs") or []:
        if not job.get("run_id"):
            continue
        _backfill_run_manifest_from_job(job)
        proven_cov = str(job.get("coverage_state") or "")
        proven_disp = str(job.get("operational_disposition") or "")
        if job.get("execution_state") not in {"exited", "failed", "interrupted"}:
            if job.get("execution_state") in {"queued", "running"}:
                stable_attempt = bool(
                    job.get("stable_queued_attempt") or job_has_stable_attempt_artifacts(job)
                )
                if stable_attempt:
                    job["stable_queued_attempt"] = True
                if job.get("run_id") and stable_attempt:
                    cov = assess_run_coverage(
                        run_id=str(job["run_id"]),
                        source=str(job["source"]),
                        since=str(job["since"]),
                        until=str(job["until"]),
                        exit_code=job.get("exit_code"),
                        cells_expected=int(job.get("cells_targeted") or 0) or None,
                    )
                    job.update(cov)
                    job["updated_at"] = _now_iso()
                elif proven_cov not in QUEUED_JOB_COVERAGE_PRESERVE and not coverage_state_blocks_requeue(
                    proven_cov, operational_disposition=proven_disp
                ):
                    job["coverage_state"] = "pending"
                if proven_disp not in {
                    "terminal_for_current_scope",
                    "needs_discovery_diagnosis",
                    "blocked_external",
                }:
                    job.setdefault("operational_disposition", "needs_retry")
            continue
        cov = assess_run_coverage(
            run_id=str(job["run_id"]),
            source=str(job["source"]),
            since=str(job["since"]),
            until=str(job["until"]),
            exit_code=job.get("exit_code"),
            cells_expected=int(job.get("cells_targeted") or 0) or None,
        )
        job.update(cov)
        apply_max_attempt_disposition(job)
        job["updated_at"] = _now_iso()
    _backfill_backlog_identity(data)
    data["reconciled_at"] = _now_iso()
    atomic_save_backlog(backlog_path, data)
    print(json.dumps(_status_counts(data["jobs"]), indent=2))
    return 0


def migrate_from_snapshot(snapshot: Path, operational: Path) -> int:
    if operational.is_file():
        print(json.dumps({"skipped": "operational exists", "path": str(operational)}))
        return 0
    if not snapshot.is_file():
        return 2
    data = _load_backlog(snapshot)
    data["migrated_from"] = snapshot.relative_to(PROJECT_ROOT).as_posix()
    data["schema_version"] = "historical_collection_backlog_v2"
    atomic_save_backlog(operational, data, backup=False)
    reconcile_jobs(operational)
    print(operational)
    return 0


def status_backlog(backlog_path: Path, *, reconcile_stale: bool = False) -> int:
    reconcile_meta: dict[str, Any] | None = None
    if reconcile_stale:
        reconcile_meta = reconcile_stale_local_running(backlog_path)
    data = _load_backlog(backlog_path)
    jobs = data.get("jobs") or []
    active = []
    if reconcile_meta and not reconcile_meta.get("skipped"):
        live_running = int(reconcile_meta.get("live_running") or 0)
    else:
        live_running = live_running_count(backlog_path)
    for j in jobs:
        if j.get("execution_state") != "running":
            continue
        derived = derive_running_job_status(j)
        active.append(
            {
                "job_id": j["job_id"],
                "pid": j.get("pid"),
                "log": j.get("log"),
                "run_id": j.get("run_id"),
                "execution_state": j.get("execution_state"),
                "coverage_state": j.get("coverage_state"),
                "derived_status": derived,
                "host": j.get("host"),
            }
        )
    payload: dict[str, Any] = {
        "states": _status_counts(jobs),
        "running": active,
        "live_running_count": live_running,
        "actionable_count": count_actionable_jobs(jobs, pass_modes=["not_executed", "recovery", "any"]),
    }
    if reconcile_meta is not None:
        payload["reconcile_stale"] = reconcile_meta
    print(json.dumps(payload, indent=2))
    return 0


def main() -> int:
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("generate")
    g.add_argument(
        "--year",
        type=int,
        action="append",
        default=None,
        help="Ano civil (repetível). Omita com --all-years ou --merge sem --year.",
    )
    g.add_argument(
        "--all-years",
        action="store_true",
        help="Gerar jobs para todos os anos na janela observada da campanha.",
    )
    g.add_argument(
        "--manifest",
        type=str,
        default=None,
        help="Manifesto de execução (relpath no repo ou absoluto). Env: COLLECTION_EXECUTION_MANIFEST.",
    )
    g.add_argument(
        "--collection-round",
        default=None,
        help="Rodada de coleta (default: collection_round do manifesto).",
    )
    g.add_argument("--quarters", type=int, nargs="*")
    g.add_argument("--out", type=Path, default=None)
    g.add_argument("--merge", action="store_true", help="Mesclar com backlog operacional sem apagar histórico")
    g.add_argument(
        "--priority",
        default="2023-Q2,2023-Q4,2023-Q1",
    )
    g.add_argument("--sources", type=str, default="", help="Filtrar fontes na geração (vírgula)")
    gf = sub.add_parser("generate-full", help="Fila integral campanha (ignora matriz histórica)")
    gf.add_argument("--out", type=Path, required=True)
    gf.add_argument("--collection-round", default="full_recollection_b11")
    gf.add_argument("--campaign-revision", default="b11_20261207")
    gf.add_argument("--run-stamp", default=None)
    gf.add_argument("--sources", type=str, default="", help="Filtrar fontes (vírgula)")
    gf.add_argument(
        "--force",
        action="store_true",
        help="Permite sobrescrever fila existente (migração explícita)",
    )
    r = sub.add_parser("run")
    r.add_argument("--backlog", type=Path, default=None)
    r.add_argument("--max-jobs", type=int, default=1)
    r.add_argument("--dry-run", action="store_true")
    r.add_argument("--sources", type=str, default="", help="Filtrar fontes na execução (vírgula)")
    r.add_argument(
        "--job-id",
        action="append",
        default=None,
        help="Executar somente job_id (repetível)",
    )
    r.add_argument(
        "--interval-label",
        default=None,
        help="Filtrar intervalo trimestral (ex. 2022-Q3)",
    )
    r.add_argument(
        "--pass-mode",
        choices=("first_pass", "recovery", "not_executed", "any"),
        default="first_pass",
        help=(
            "first_pass: sem tentativa; recovery: reprocessar períodos já tentados; "
            "not_executed: só first_pass em lotes com célula not_executed (não usar recovery)"
        ),
    )
    r.add_argument(
        "--balance-sources",
        action="store_true",
        help="Round-robin entre fontes no lote (B.25 — diversidade first_pass)",
    )
    r.add_argument(
        "--source-caps",
        default="",
        help="Limites por fonte no lote balanceado (ex.: valor:2,agencia_publica:2,arsesp:1)",
    )
    st = sub.add_parser("status")
    st.add_argument("--backlog", type=Path, default=None)
    st.add_argument(
        "--reconcile-stale",
        action="store_true",
        help="Reidrata running órfão local antes de reportar status",
    )
    rec = sub.add_parser("reconcile")
    rec.add_argument("--backlog", type=Path, default=None)
    stop_req = sub.add_parser("request-stop", help="Parada coordenada após o lote atual")
    stop_req.add_argument("--note", type=str, default="")
    stop_clr = sub.add_parser("clear-stop", help="Remove pedido de parada entre lotes")
    pol = sub.add_parser("apply-source-policy", help="Atualiza suspensões operacionais a partir da fila")
    pol.add_argument("--backlog", type=Path, default=None)
    sus = sub.add_parser("suspend-source", help="Suspende coleta cega de uma fonte (operacional)")
    sus.add_argument("--source", required=True)
    sus.add_argument("--reason", required=True)
    res = sub.add_parser("resume-source", help="Libera fonte após correção validada")
    res.add_argument("--source", required=True)
    res.add_argument("--reason", required=True)
    res.add_argument("--campaign-revision", default=None)
    res.add_argument("--validation-note", default=None)
    mig = sub.add_parser("migrate")
    mig.add_argument("--from", dest="from_path", type=Path, default=_SNAPSHOT_B6)
    mig.add_argument("--to", dest="to_path", type=Path, default=_OPERATIONAL)
    args = p.parse_args()
    backlog_path = getattr(args, "backlog", None) or _default_backlog_path()

    if args.cmd == "migrate":
        return migrate_from_snapshot(args.from_path, args.to_path)

    if args.cmd == "generate":
        if args.manifest:
            os.environ["COLLECTION_EXECUTION_MANIFEST"] = str(
                resolve_execution_manifest_path(args.manifest)
            )
        man = load_execution_manifest(args.manifest)
        temporal = manifest_temporal_summary(man)
        cr = args.collection_round or manifest_collection_round(man)
        src_set = {s.strip() for s in args.sources.split(",") if s.strip()} or None
        pri = [x.strip() for x in args.priority.split(",") if x.strip()]
        if args.all_years or (args.merge and not args.year):
            year_values: list[int | None] = [None]
        elif args.year:
            year_values = list(args.year)
        else:
            year_values = [2023]
        with backlog_supervisor_lock():
            payload: dict[str, Any] | None = None
            for year_val in year_values:
                part = generate_jobs(
                    year=year_val,
                    quarters=args.quarters,
                    sources=src_set,
                    priority_quarters=pri,
                    collection_round=cr,
                )
                payload = part if payload is None else merge_generate_jobs(payload, part)
            assert payload is not None
            identity = _execution_identity(man)
            payload.update(identity)
            payload["collection_round"] = cr
            out = args.out or backlog_path
            if args.merge or out == _OPERATIONAL:
                existing = _load_backlog(out) if out.is_file() else {"jobs": []}
                payload = merge_generate_jobs(existing, payload)
            atomic_save_backlog(out, payload)
            if out == _OPERATIONAL:
                stamp = datetime.now(_TZ).strftime("%Y%m%d_%H%M%S")
                snap = PROJECT_ROOT / f"docs/research_trail/historical_collection_backlog_snapshot_{stamp}.json"
                shutil.copy2(out, snap)
        print(out)
        print(json.dumps({"jobs": len(payload["jobs"])}, indent=2))
        return 0
    if args.cmd == "generate-full":
        src_set = {s.strip() for s in args.sources.split(",") if s.strip()} or None
        with backlog_supervisor_lock():
            if args.out.is_file() and not args.force:
                raise SystemExit(
                    f"recusa: {args.out} já existe; use --force para migração explícita"
                )
            if args.out.is_file() and args.force:
                stamp = datetime.now(_TZ).strftime("%Y%m%d_%H%M%S")
                backup = args.out.with_name(f"{args.out.name}.pre_force_{stamp}")
                shutil.copy2(args.out, backup)
            payload = generate_full_recollection_jobs(
                collection_round=args.collection_round,
                campaign_revision=args.campaign_revision,
                sources=src_set,
                run_stamp=args.run_stamp,
            )
            atomic_save_backlog(args.out, payload)
        print(args.out)
        nominal_cells = sum(int(j.get("cells_targeted") or 0) for j in payload["jobs"])
        print(
            json.dumps(
                {
                    "jobs": len(payload["jobs"]),
                    "collection_round": args.collection_round,
                    "nominal_cells_sum": nominal_cells,
                },
                indent=2,
            )
        )
        return 0
    if args.cmd == "run":
        src_set = {s.strip() for s in args.sources.split(",") if s.strip()} or None
        job_id_set = set(args.job_id) if args.job_id else None
        try:
            caps = _parse_source_caps(getattr(args, "source_caps", "") or "")
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 2
        return run_jobs(
            backlog_path=backlog_path,
            max_jobs=args.max_jobs,
            dry_run=args.dry_run,
            sources=src_set,
            job_ids=job_id_set,
            interval_label=args.interval_label,
            pass_mode=args.pass_mode,
            balance_sources=bool(getattr(args, "balance_sources", False)),
            source_caps=caps or None,
        )
    if args.cmd == "reconcile":
        return reconcile_jobs(backlog_path)
    if args.cmd == "request-stop":
        request_stop_after_batch(note=args.note)
        print(_STOP_AFTER_BATCH)
        return 0
    if args.cmd == "clear-stop":
        clear_stop_after_batch()
        return 0
    if args.cmd == "apply-source-policy":
        policy = apply_source_policy_from_backlog(backlog_path)
        print(json.dumps(policy.get("suspended") or {}, indent=2))
        return 0
    if args.cmd == "suspend-source":
        suspend_source(args.source, reason=args.reason)
        print(json.dumps(_load_source_policy().get("suspended") or {}, indent=2))
        return 0
    if args.cmd == "resume-source":
        resume_source(
            args.source,
            reason=args.reason,
            campaign_revision=args.campaign_revision,
            validation_note=args.validation_note,
        )
        print(json.dumps(_load_source_policy().get("suspended") or {}, indent=2))
        return 0
    reconcile_stale = bool(getattr(args, "reconcile_stale", False))
    return status_backlog(backlog_path, reconcile_stale=reconcile_stale)


if __name__ == "__main__":
    raise SystemExit(main())