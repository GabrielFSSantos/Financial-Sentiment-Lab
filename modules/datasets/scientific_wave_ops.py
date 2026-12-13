"""Operações compartilhadas dos runners de onda científica (B.49+)."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, TextIO
from zoneinfo import ZoneInfo

import hashlib

from modules.datasets.exec_plan_evidence import resolve_trail_relpath
from modules.scrapers import PROJECT_ROOT
from modules.scrapers.benchmark.inventory import build_inventory
from modules.scrapers.campaign.collection_execution_manifest import (
    ExecutionManifestError,
    load_execution_manifest,
    manifest_collection_round,
    manifest_temporal_summary,
    resolve_execution_manifest_path,
)
from modules.scrapers.scripts.build_global_coverage_matrix import build_matrix

_OPERATIONAL_BACKLOG = (
    PROJECT_ROOT / "data/campaigns/sabesp_expansao_2026/operational/historical_collection_backlog.json"
)
_TRAIL = PROJECT_ROOT / "docs/research_trail"
_BACKLOG_PROGRESS_LOG_DIR = (
    PROJECT_ROOT / "outputs/campaigns/sabesp_expansao_2026/scrape/backlog_logs"
)
_TZ_SP = ZoneInfo("America/Sao_Paulo")
_BENCHMARK_DEFAULT = "benchmark_inventory_individual_20261210.json"


def parse_backlog_run_stdout(stdout: str) -> dict[str, Any]:
    """Interpreta stdout do CLI backlog (um JSON ou NDJSON; stop_after_batch pode prefixar outro objeto)."""
    text = (stdout or "").strip()
    if not text:
        return {}
    try:
        payload = json.loads(text)
        return payload if isinstance(payload, dict) else {}
    except json.JSONDecodeError:
        pass
    decoder = json.JSONDecoder()
    idx = 0
    last: dict[str, Any] | None = None
    while idx < len(text):
        while idx < len(text) and text[idx].isspace():
            idx += 1
        if idx >= len(text):
            break
        obj, end = decoder.raw_decode(text, idx)
        idx = end
        if isinstance(obj, dict):
            last = obj
    if last is None:
        raise json.JSONDecodeError("no json object in backlog stdout", text, 0)
    return last


def benchmark_inventory_trail_name(*, wave_tag: str, stamp: str) -> str:
    return f"benchmark_inventory_individual_{wave_tag.lower()}_{stamp}.json"


def materialize_benchmark_inventory(
    stamp: str,
    *,
    wave_tag: str = "b49",
    dry_run: bool = False,
    fallback_relpath: str | None = None,
) -> str:
    """Retorna relpath **somente** sob docs/research_trail (contrato load_exec_plan_evidence)."""
    rel = benchmark_inventory_trail_name(wave_tag=wave_tag, stamp=stamp)
    out = resolve_trail_relpath(rel)
    force_rebuild = os.environ.get("BENCHMARK_INVENTORY_FORCE_REBUILD", "").strip() in {
        "1",
        "true",
        "yes",
    }
    if out.is_file() and not force_rebuild:
        return rel
    if dry_run:

        def _norm(rel: str) -> str:
            text = rel.replace("\\", "/").lstrip("/")
            if text.startswith("docs/research_trail/"):
                return text[len("docs/research_trail/") :]
            return text

        for candidate in (
            fallback_relpath,
            benchmark_inventory_trail_name(wave_tag=wave_tag, stamp="20261210_194700"),
            _BENCHMARK_DEFAULT,
        ):
            if candidate and resolve_trail_relpath(_norm(candidate)).is_file():
                return _norm(candidate)
        return _BENCHMARK_DEFAULT
    payload = build_inventory(
        sources_path=PROJECT_ROOT
        / "configs/campaigns/sabesp_expansao_2026/benchmark/inventory_sources.yaml",
        exame_audit_path=PROJECT_ROOT / "docs/research_trail/exame_editorial_audit_20261209.json",
        previous_inventory_path=PROJECT_ROOT / resolve_trail_relpath(_BENCHMARK_DEFAULT),
        family_registry_path=PROJECT_ROOT
        / "docs/research_trail/cvm_ri_document_families_20261210.json",
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return rel


_B39_MATRIX_REL = "global_coverage_matrix_b39_recoleta_20261210_001333.json"


def _cell_state_key(cell: dict[str, Any]) -> tuple[str, int, int]:
    return (
        str(cell.get("source") or ""),
        int(cell.get("year") or 0),
        int(cell.get("month") or 0),
    )


def _load_json_path(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


def _read_p7_matrix_path(p7_relpath: str) -> str | None:
    path = (
        resolve_trail_relpath(p7_relpath)
        if p7_relpath.startswith("docs/")
        else PROJECT_ROOT / p7_relpath
    )
    return (_load_json_path(path).get("coverage_matrix_path") or None)


def summarize_matrix_diff(
    predecessor: dict[str, Any], successor: dict[str, Any]
) -> dict[str, Any]:
    """Diff célula a célula (estado consolidado) entre matrizes."""
    prev = {_cell_state_key(c): str(c.get("consolidated_state") or "") for c in predecessor.get("cells") or []}
    succ = {_cell_state_key(c): str(c.get("consolidated_state") or "") for c in successor.get("cells") or []}
    keys = set(prev) | set(succ)
    changed: list[dict[str, Any]] = []
    for key in sorted(keys):
        p_st, s_st = prev.get(key), succ.get(key)
        if p_st != s_st:
            changed.append(
                {
                    "source": key[0],
                    "year": key[1],
                    "month": key[2],
                    "predecessor_state": p_st,
                    "successor_state": s_st,
                }
            )
    return {
        "predecessor_cells": len(prev),
        "successor_cells": len(succ),
        "changed_cells": len(changed),
        "changed_sample": changed[:40],
    }


def materialize_coverage_matrix_successor(
    stamp: str,
    *,
    wave_tag: str = "b51",
    collection_round: str | None = None,
    manifest_path: str | None = None,
) -> str:
    man = load_execution_manifest(manifest_path)
    cr = collection_round or manifest_collection_round(man)
    rel = f"global_coverage_matrix_{wave_tag}_recoleta_{stamp}.json"
    out = resolve_trail_relpath(rel)
    if out.is_file():
        return rel
    payload = build_matrix(collection_round=cr)
    payload["wave_label"] = wave_tag.upper()
    payload["collection_round"] = cr
    payload["execution_manifest"] = resolve_execution_manifest_path(manifest_path).relative_to(
        PROJECT_ROOT
    ).as_posix()
    payload["temporal"] = manifest_temporal_summary(man)
    payload["matrix_successor_of"] = _B39_MATRIX_REL
    b39_path = resolve_trail_relpath(_B39_MATRIX_REL)
    if b39_path.is_file():
        predecessor = json.loads(b39_path.read_text(encoding="utf-8"))
        payload["predecessor_matrix_diff"] = summarize_matrix_diff(predecessor, payload)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return rel


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def _flush_checkpoint(result: dict[str, Any], checkpoint_path: Path | None) -> None:
    if checkpoint_path is None:
        return
    ck = {**result, "checkpoint_written_at": datetime.now(_TZ_SP).isoformat()}
    _atomic_write_json(checkpoint_path, ck)


def _resolve_backlog_progress_log(progress_log_path: str | Path | None) -> Path:
    if progress_log_path is not None:
        return Path(progress_log_path)
    stamp = datetime.now(_TZ_SP).strftime("%Y%m%d_%H%M%S")
    return _BACKLOG_PROGRESS_LOG_DIR / f"wave_runner_backlog_ops_{stamp}.log"


def _emit_backlog_progress(message: str, *, log_path: Path) -> None:
    line = f"[backlog_ops] {datetime.now(_TZ_SP).isoformat()} {message}\n"
    sys.stderr.write(line)
    sys.stderr.flush()
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8") as handle:
        handle.write(line)


def _run_backlog_subprocess(
    cmd: list[str],
    *,
    env: dict[str, str],
    stderr_sink: TextIO | None = None,
    progress_log: Path | None = None,
    progress_label: str | None = None,
) -> subprocess.CompletedProcess[str]:
    """Captura stdout (JSON contrato); stderr é encaminhado incrementalmente ao sink."""
    if progress_log is not None and progress_label:
        _emit_backlog_progress(f"subprocess:start {progress_label}", log_path=progress_log)
    sink = stderr_sink or sys.stderr
    proc = subprocess.Popen(
        cmd,
        cwd=PROJECT_ROOT,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    err_parts: list[str] = []

    def _forward_stderr() -> None:
        assert proc.stderr is not None
        for chunk in iter(lambda: proc.stderr.read(4096), ""):
            err_parts.append(chunk)
            sink.write(chunk)
            if hasattr(sink, "flush"):
                sink.flush()

    forwarder = threading.Thread(target=_forward_stderr, daemon=True)
    forwarder.start()
    assert proc.stdout is not None
    stdout = proc.stdout.read()
    proc.wait()
    forwarder.join(timeout=30)
    if progress_log is not None and progress_label:
        _emit_backlog_progress(
            f"subprocess:done {progress_label} exit={proc.returncode}",
            log_path=progress_log,
        )
    return subprocess.CompletedProcess(cmd, proc.returncode, stdout, "".join(err_parts))


def run_backlog_ops(
    *,
    max_jobs: int,
    skip_run: bool,
    dry_run: bool,
    manifest_path: str | None = None,
    max_batches: int = 3,
    skip_reconcile: bool = False,
    skip_generate: bool = False,
    checkpoint_path: str | Path | None = None,
    pass_modes: list[str] | None = None,
    require_manifest: bool = True,
    progress_log_path: str | Path | None = None,
) -> dict[str, Any]:
    py = sys.executable
    try:
        man_path = resolve_execution_manifest_path(manifest_path)
        if require_manifest:
            load_execution_manifest(manifest_path, required=True)
    except ExecutionManifestError as exc:
        return {
            "backlog_path": str(_OPERATIONAL_BACKLOG),
            "jobs_started": 0,
            "ok": False,
            "error": str(exc),
        }
    man_rel = man_path.relative_to(PROJECT_ROOT).as_posix()
    env = {
        **os.environ,
        "PYTHONPATH": str(PROJECT_ROOT),
        "PYTHONDONTWRITEBYTECODE": "1",
        "COLLECTION_EXECUTION_MANIFEST": str(man_path),
    }
    ck_path = Path(checkpoint_path) if checkpoint_path else None
    progress_log = _resolve_backlog_progress_log(progress_log_path)
    result: dict[str, Any] = {
        "backlog_path": str(_OPERATIONAL_BACKLOG),
        "jobs_started": 0,
        "execution_manifest": man_rel,
        "partial_work_remaining": False,
        "progress_log": str(progress_log.relative_to(PROJECT_ROOT)),
    }
    _emit_backlog_progress("run_backlog_ops:start", log_path=progress_log)
    if not _OPERATIONAL_BACKLOG.is_file():
        result["error"] = "operational_backlog_missing"
        result["ok"] = False
        _flush_checkpoint(result, ck_path)
        return result
    if dry_run:
        result["dry_run"] = True
        result["mutating_steps_skipped"] = ["reconcile", "generate", "run"]
        result["ok"] = True
        return result
    prelude: list[list[str]] = []
    if not skip_reconcile:
        prelude.append(
            [py, "-m", "modules.scrapers.scripts.historical_collection_backlog", "reconcile"]
        )
    if not skip_generate:
        prelude.append(
            [
                py,
                "-m",
                "modules.scrapers.scripts.historical_collection_backlog",
                "generate",
                "--merge",
                "--all-years",
                "--manifest",
                man_rel,
            ]
        )
    result["ok"] = True
    for cmd in prelude:
        step_name = cmd[3] if len(cmd) > 3 else "unknown"
        _emit_backlog_progress(f"prelude:{step_name}", log_path=progress_log)
        proc = _run_backlog_subprocess(
            cmd,
            env=env,
            progress_log=progress_log,
            progress_label=step_name,
        )
        step = {
            "cmd": " ".join(cmd),
            "exit_code": proc.returncode,
            "stdout_tail": (proc.stdout or "")[-500:],
        }
        result.setdefault("steps", []).append(step)
        _flush_checkpoint(result, ck_path)
        if proc.returncode != 0:
            result["ok"] = False
            result["error"] = f"backlog_step_failed:{cmd[3] if len(cmd) > 3 else 'unknown'}"
            return result
    if skip_run:
        result["run_skipped"] = True
        _flush_checkpoint(result, ck_path)
        return result
    modes = pass_modes or ["not_executed"]
    batches = max(1, int(max_batches))
    actionable_before_run = _actionable_backlog_count(modes)
    result["actionable_before_run"] = actionable_before_run
    total_started = 0
    interrupted = False
    try:
        for mode in modes:
            run_cmd = [
                py,
                "-m",
                "modules.scrapers.scripts.historical_collection_backlog",
                "run",
                "--max-jobs",
                str(max_jobs),
                "--pass-mode",
                mode,
                "--balance-sources",
            ]
            for batch_idx in range(batches):
                run_label = f"{mode}:batch{batch_idx + 1}"
                _emit_backlog_progress(f"run:{run_label}", log_path=progress_log)
                proc = _run_backlog_subprocess(
                    run_cmd,
                    env=env,
                    progress_log=progress_log,
                    progress_label=run_label,
                )
                result.setdefault("steps", []).append(
                    {
                        "cmd": " ".join(run_cmd),
                        "batch": batch_idx + 1,
                        "pass_mode": mode,
                        "exit_code": proc.returncode,
                        "stdout": proc.stdout,
                    }
                )
                _flush_checkpoint(result, ck_path)
                if proc.returncode != 0:
                    result["ok"] = False
                    result["error"] = "backlog_run_failed"
                    return result
                try:
                    payload = parse_backlog_run_stdout(proc.stdout or "")
                    started = int(payload.get("started") or 0)
                    if payload.get("honored") == "stop_after_batch":
                        result["stop_after_batch_honored"] = True
                except json.JSONDecodeError as exc:
                    result["ok"] = False
                    result["error"] = f"backlog_run_invalid_json:{exc}"
                    result["stdout_parse_failed"] = (proc.stdout or "")[:800]
                    _flush_checkpoint(result, ck_path)
                    return result
                total_started += started
                if started == 0:
                    if actionable_before_run > 0 and total_started == 0:
                        result["zero_progress_detected"] = True
                    break
    except KeyboardInterrupt:
        interrupted = True
        result["interrupted"] = True
        result["interrupted_signal"] = "KeyboardInterrupt"
    result["jobs_started"] = total_started
    if interrupted:
        result["ok"] = True
        result["partial_work_remaining"] = True
        result["error"] = None
    elif total_started > 0:
        result["partial_work_remaining"] = True
    result.update(summarize_operational_backlog(pass_modes=pass_modes))
    _flush_checkpoint(result, ck_path)
    _emit_backlog_progress(
        f"run_backlog_ops:finish ok={result.get('ok')} jobs_started={result.get('jobs_started')}",
        log_path=progress_log,
    )
    return result


def _actionable_backlog_count(pass_modes: list[str] | None = None) -> int:
    from modules.scrapers.scripts.historical_collection_backlog import count_actionable_jobs

    if not _OPERATIONAL_BACKLOG.is_file():
        return 0
    try:
        data = json.loads(_OPERATIONAL_BACKLOG.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return 0
    if not isinstance(data, dict):
        return 0
    jobs = [j for j in (data.get("jobs") or []) if isinstance(j, dict)]
    modes = pass_modes or ["not_executed", "recovery", "any"]
    return count_actionable_jobs(jobs, pass_modes=modes)


def summarize_operational_backlog(
    *,
    pass_modes: list[str] | None = None,
) -> dict[str, Any]:
    """Contagens operacionais a partir do backlog persistente (P7 execução)."""
    if not _OPERATIONAL_BACKLOG.is_file():
        return {
            "backlog_present": False,
            "jobs_total": 0,
            "jobs_remaining_actionable": 0,
            "backlog_missing_error": True,
        }
    try:
        data = json.loads(_OPERATIONAL_BACKLOG.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        # Ilegível ≠ esgotada: contagem desconhecida, nunca 0.
        return {
            "backlog_present": True,
            "backlog_corrupt": True,
            "jobs_total": None,
            "jobs_remaining_actionable": None,
        }
    if not isinstance(data, dict):
        return {
            "backlog_present": True,
            "backlog_corrupt": True,
            "jobs_total": None,
            "jobs_remaining_actionable": None,
        }
    jobs = [j for j in (data.get("jobs") or []) if isinstance(j, dict)]
    by_exec: dict[str, int] = {}
    by_cov: dict[str, int] = {}
    modes = pass_modes or ["not_executed", "recovery", "any"]
    actionable = _actionable_backlog_count(modes)
    for job in jobs:
        ex = str(job.get("execution_state") or "unknown")
        cov = str(job.get("coverage_state") or "unknown")
        by_exec[ex] = by_exec.get(ex, 0) + 1
        by_cov[cov] = by_cov.get(cov, 0) + 1
    unverified_identity = sum(
        1
        for job in jobs
        if any(
            (job.get("identity_provenance") or {}).get(k) == "backfill_unverified"
            for k in (
                "collection_round",
                "campaign_revision",
                "execution_manifest",
                "execution_manifest_sha256",
                "effective_until",
            )
        )
    )
    return {
        "backlog_present": True,
        "jobs_total": len(jobs),
        "jobs_by_execution_state": by_exec,
        "jobs_by_coverage_state": by_cov,
        "jobs_remaining_actionable": actionable,
        "jobs_remaining_actionable_pass_modes": modes,
        "jobs_with_unverified_identity_backfill": unverified_identity,
        "collection_round": data.get("collection_round"),
    }


def load_p7_backlog_immutable_trail(
    *,
    wave_tag: str,
    predecessor_stamp: str,
) -> dict[str, Any] | None:
    """Snapshot publicado do predecessor — não reflete fila ao vivo."""
    path = _TRAIL / f"p7_backlog_execution_{wave_tag}_{predecessor_stamp}.json"
    if not path.is_file():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None
    return payload if isinstance(payload, dict) else None


def build_backlog_summary_for_consolidate(
    *,
    wave_tag: str,
    predecessor_stamp: str,
    pass_modes: list[str] | None = None,
) -> dict[str, Any]:
    """Consolidação: trilha imutável do predecessor + overlay operacional ao vivo."""
    live = summarize_operational_backlog(pass_modes=pass_modes)
    immutable = load_p7_backlog_immutable_trail(
        wave_tag=wave_tag,
        predecessor_stamp=predecessor_stamp,
    )
    base: dict[str, Any] = {
        "ok": True,
        "only_consolidate": True,
        "partial_work_remaining": bool(live.get("jobs_remaining_actionable")),
        "trail_mode": "immutable_predecessor_plus_live_overlay",
        "operational_backlog_live": live,
    }
    if immutable:
        skip = frozenset({"checkpoint_written_at"})
        for key, value in immutable.items():
            if key not in skip:
                base[key] = value
        base["immutable_trail_source"] = (
            f"docs/research_trail/p7_backlog_execution_{wave_tag}_{predecessor_stamp}.json"
        )
        base["immutable_trail_copied_at"] = datetime.now(_TZ_SP).isoformat()
    else:
        base["immutable_trail_missing"] = True
        base.update(live)
    return base


def classify_runner_exit(
    *,
    dry_run: bool,
    integrity_ok: bool,
    all_contract_registered: bool,
    package_integrity_ok: bool,
    scientific_approved: bool,
    backlog_ok: bool = True,
    backlog_partial: bool = False,
    technical_semantics_ok: bool = True,
) -> tuple[int, str]:
    """1 = falha técnica; 2 = técnico ok, científico pendente; 0 = tudo ok."""
    if dry_run:
        if integrity_ok and all_contract_registered:
            return 0, "dry_run_preview_ok"
        return 1, "dry_run_technical_preview_failed"

    if not backlog_ok:
        return 1, "backlog_technical_failure"

    technical_ok = (
        integrity_ok
        and all_contract_registered
        and package_integrity_ok
        and technical_semantics_ok
    )
    if not technical_ok:
        return 1, "technical_failure"
    if not scientific_approved:
        if backlog_partial:
            return 0, "operational_partial_work_remaining"
        return 2, "scientific_pending"
    return 0, "complete"


REQUIRED_PACKAGE_ARTIFACT_ROLES: tuple[str, ...] = (
    "coverage_matrix",
    "p6_benchmark_inventory",
    "p7_coverage_reconciliation",
    "p7_backlog_execution",
    "per_source_audit",
    "pertinence_split",
    "compliance_matrix",
    "source_contract_verification",
    "post_2026_resume_runbook",
    "pdf_runtime_validation",
    "institutional_recovery_diagnostics",
    "institutional_recovery_execution",
    "predecessor_package",
)


def missing_required_artifact_roles(artifact_paths: dict[str, Any]) -> list[str]:
    """Papéis obrigatórios ausentes do índice (inclui ``benchmark_inventory_<onda>``)."""
    missing = [role for role in REQUIRED_PACKAGE_ARTIFACT_ROLES if not artifact_paths.get(role)]
    if not any(k.startswith("benchmark_inventory_") and v for k, v in artifact_paths.items()):
        missing.append("benchmark_inventory_<wave>")
    return missing


def validate_delivery_semantics(
    *,
    wave: str,
    stamp: str,
    p6: dict[str, Any],
    sources: dict[str, Any],
    compliance: dict[str, Any],
    artifact_paths: dict[str, str],
) -> dict[str, Any]:
    integrity = p6.get("integrity_gate") or {}
    scientific = p6.get("scientific_gate") or {}
    missing_roles = missing_required_artifact_roles(artifact_paths)
    checks: list[dict[str, Any]] = [
        {
            "id": "required_artifact_roles",
            "ok": not missing_roles,
            "missing": missing_roles,
        },
        {
            "id": "wave_label",
            "ok": str(p6.get("wave") or "").upper() == wave.upper(),
        },
        {
            "id": "p6_schema",
            "ok": p6.get("schema_version") == "p6_benchmark_inventory_v1",
        },
        {
            "id": "integrity_gate",
            "ok": bool(integrity.get("ok")),
        },
        {
            "id": "sources_contract_14",
            "ok": bool(sources.get("all_contract_registered")),
        },
        {
            "id": "compliance_schema",
            "ok": (compliance.get("schema_version") or "").startswith("exec_plan_compliance"),
        },
        {
            "id": "scientific_approved",
            "ok": bool(scientific.get("approved")),
            "scientific_only": True,
        },
    ]
    cov_artifact = artifact_paths.get("coverage_matrix")
    p7_artifact = artifact_paths.get("p7_coverage_reconciliation")
    if cov_artifact and p7_artifact:
        cov_path = (
            resolve_trail_relpath(cov_artifact.replace("docs/research_trail/", ""))
            if cov_artifact.startswith("docs/")
            else PROJECT_ROOT / cov_artifact
        )
        checks.append(
            {
                "id": "coverage_matrix_materialized",
                "ok": cov_path.is_file()
                and bool(_load_json_path(cov_path).get("matrix_cells_content_sha256")),
            }
        )
        if cov_path.is_file():
            checks.append(
                {
                    "id": "coverage_matrix_file_hash",
                    "ok": True,
                    "sha256": hashlib.sha256(cov_path.read_bytes()).hexdigest(),
                }
            )
        p7_matrix = _read_p7_matrix_path(p7_artifact)
        checks.append(
            {
                "id": "p7_points_at_successor_matrix",
                "ok": p7_matrix == cov_artifact,
                "expected": cov_artifact,
                "actual": p7_matrix,
            }
        )
    temporal = manifest_temporal_summary()
    checks.append(
        {
            "id": "temporal_observed_until_not_future",
            "ok": temporal.get("observed_until", "") <= temporal.get("planned_end", ""),
        }
    )
    _HISTORICAL_REF_KEYS = frozenset(
        {
            "ledger",
            "consolidation_input",
            "views_manifest",
            "duplicate_families",
            "inventory_summary",
            "freeze_readiness_b46",
            "acceptance_b46",
        }
    )
    pred_artifact = artifact_paths.get("predecessor_package")
    if pred_artifact:
        pred_path = (
            resolve_trail_relpath(pred_artifact.replace("docs/research_trail/", ""))
            if pred_artifact.startswith("docs/")
            else PROJECT_ROOT / pred_artifact
        )
        checks.append(
            {
                "id": "predecessor_package_exists",
                "ok": pred_path.is_file(),
                "path": pred_artifact,
            }
        )
    runbook_index = artifact_paths.get("post_2026_resume_runbook")
    runbook_field = artifact_paths.get("resume_runbook_field")
    if runbook_index and runbook_field:
        checks.append(
            {
                "id": "resume_runbook_matches_artifact_index",
                "ok": runbook_index == runbook_field,
                "expected": runbook_index,
                "actual": runbook_field,
            }
        )
    for key, relpath in artifact_paths.items():
        if key == "predecessor_package":
            continue
        path = (
            resolve_trail_relpath(relpath.replace("docs/research_trail/", ""))
            if relpath.startswith("docs/")
            else PROJECT_ROOT / relpath
        )
        if key in _HISTORICAL_REF_KEYS:
            checks.append(
                {
                    "id": f"artifact_historical_ref_{key}",
                    "ok": path.is_file(),
                    "role": "historical_reference",
                    "path": relpath,
                }
            )
            continue
        stale_wave = re.search(r"_b4[0-8]_", relpath.lower())
        if stale_wave and wave.upper() not in relpath.upper():
            checks.append(
                {
                    "id": f"artifact_wave_title_{key}",
                    "ok": False,
                    "detail": f"artefato referencia onda anterior: {relpath}",
                }
            )
        elif stamp not in relpath and key.endswith(("_b49", "benchmark_inventory_b49")):
            continue
        elif stamp in relpath or key in {
            "ledger",
            "consolidation_input",
            "views_manifest",
            "duplicate_families",
            "inventory_summary",
            "freeze_readiness_b46",
            "acceptance_b46",
        }:
            checks.append(
                {
                    "id": f"artifact_exists_{key}",
                    "ok": path.is_file(),
                }
            )
    technical_checks = [c for c in checks if not c.get("scientific_only")]
    scientific_checks = [c for c in checks if c.get("scientific_only")]
    return {
        "wave": wave,
        "stamp": stamp,
        "technical_semantics_ok": all(c["ok"] for c in technical_checks),
        "scientific_semantics_ok": all(c["ok"] for c in scientific_checks),
        "checks": checks,
    }