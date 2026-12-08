"""Inventário exclusivo da rodada ``full_recollection_b11`` (manifesto + CSV auditado)."""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from modules.scrapers import PROJECT_ROOT
from modules.scrapers.campaign.csv_run_audit import audit_csv_file, resolve_run_csv
from modules.scrapers.campaign.loader import read_run_manifest
from modules.scrapers.campaign.target_pertinence import classify_campaign_row
from modules.scrapers.schema.csv import dedupe_key, read_csv

_TZ = ZoneInfo("America/Sao_Paulo")
_CAMPAIGN = "sabesp_expansao_2026"
_COLLECTION_ROUND = "full_recollection_b11"

_SUCCESSOR_RE = re.compile(r"_succ_(b\d+)_(\d{8})$")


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


def _successor_rank(run_id: str) -> tuple[int, str]:
    m = _SUCCESSOR_RE.search(run_id)
    if m:
        wave = m.group(1)
        stamp = m.group(2)
        wave_ord = {"b13": 1, "b14": 2, "b15": 3}.get(wave, 0)
        return (wave_ord, stamp)
    return (0, run_id)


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
        rows.append(
            RunLineage(
                run_id=run_dir.name,
                job_id=str(manifest.get("backlog_job_id") or "") or None,
                source=str(manifest.get("source") or "").strip() or None,
                campaign_revision=str(manifest.get("campaign_revision") or "") or None,
                manifest_path=(run_dir / "run_manifest.json").relative_to(PROJECT_ROOT).as_posix(),
            )
        )
    return rows


def _canonical_run_for_job(
    job: dict[str, Any],
    lineage: list[RunLineage],
) -> str | None:
    preferred = str(job.get("run_id") or "").strip()
    candidates = list(lineage)
    if not candidates:
        return preferred or None
    candidate_ids = {c.run_id for c in candidates}
    if preferred and preferred in candidate_ids:
        return preferred
    ordered = sorted((c.run_id for c in candidates), key=_successor_rank, reverse=True)
    return ordered[0] if ordered else None


def _row_integrity(row: dict[str, str]) -> str:
    body = (row.get("noticia") or "").strip()
    title = (row.get("titulo") or "").strip()
    if not body:
        return "empty_body"
    if title and body == title:
        return "title_only"
    if len(body) < 40 and not re.search(r"\b(sabesp|sbsp3)\b", body, re.I):
        return "suspicious_short"
    return "structurally_ok"


def _classify_row(row: dict[str, str]) -> dict[str, str]:
    body = str(row.get("noticia") or "")
    titulo = str(row.get("titulo") or "")
    return classify_campaign_row(
        empresa=str(row.get("empresa") or ""),
        body=body,
        titulo=titulo,
    )


def _merge_job_documents(
    *,
    run_ids: list[str],
    source: str,
    since: str,
    until: str,
) -> dict[str, Any]:
    by_dedupe: dict[str, dict[str, Any]] = {}
    occurrences = 0
    for run_id in run_ids:
        path = resolve_run_csv(campaign_id=_CAMPAIGN, run_id=run_id, source=source)
        if not path.is_file():
            continue
        try:
            rows = read_csv(path)
        except OSError:
            continue
        for row in rows:
            occurrences += 1
            key = dedupe_key(row) or f"id:{row.get('id')}"
            prev = by_dedupe.get(key)
            entry = {
                "record_id": row.get("id"),
                "url": row.get("url"),
                "run_id": run_id,
                "integrity": _row_integrity(row),
                "pertinence": _classify_row(row),
            }
            if prev is None or run_id > prev.get("run_id", ""):
                by_dedupe[key] = entry
    merged = list(by_dedupe.values())
    pert = Counter()
    integrity = Counter()
    for item in merged:
        integrity[item["integrity"]] += 1
        pert[item["pertinence"]["pertinence_disposition"]] += 1
    eligible = sum(
        1
        for item in merged
        if item["integrity"] == "structurally_ok"
        and item["pertinence"].get("target_view_eligible") == "true"
    )
    review = sum(
        1
        for item in merged
        if item["pertinence"].get("review_bucket") == "pertinence_review"
    )
    quarantine = sum(
        1
        for item in merged
        if item["pertinence"].get("review_bucket") == "exclude_target_view"
    )
    return {
        "occurrences_all_runs": occurrences,
        "distinct_dedupe_keys": len(merged),
        "structurally_ok": integrity.get("structurally_ok", 0),
        "empty_body": integrity.get("empty_body", 0),
        "title_only": integrity.get("title_only", 0),
        "pertinent_target_view": eligible,
        "pertinence_review": review,
        "quarantine_exclude": quarantine,
        "pertinence_counts": dict(pert),
        "integrity_counts": dict(integrity),
        "run_ids_merged": run_ids,
        "window_since": since,
        "window_until": until,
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
    for jid, job in sorted(backlog_jobs.items()):
        if job.get("collection_round") != collection_round:
            continue
        source = str(job.get("source") or "")
        if jid in running_jobs:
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
        if str(job.get("execution_state") or "") not in {"exited", "interrupted", "failed"}:
            continue
        lineage = by_job.get(jid, [])
        if str(job.get("execution_state") or "") != "exited":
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
        run_ids_lineage = sorted({r.run_id for r in lineage})
        canonical = _canonical_run_for_job(job, lineage)
        if not canonical:
            continue
        since = str(job.get("since") or "")[:10]
        until = str(job.get("until") or "")[:10]
        csv_path = resolve_run_csv(
            campaign_id=_CAMPAIGN, run_id=canonical, source=source
        )
        audit = audit_csv_file(csv_path, window_since=since, window_until=until)
        merged = _merge_job_documents(
            run_ids=run_ids_lineage or [canonical],
            source=source,
            since=since,
            until=until,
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
                "canonical_run_id": canonical,
                "lineage_run_ids": run_ids_lineage,
                "campaign_revision": job.get("campaign_revision"),
                "csv_audit": audit,
                "dedupe_merge": merged,
            }
        )

    source_table: dict[str, dict[str, Any]] = {}
    for src in sources:
        source_table[src] = {
            "occurrences": 0,
            "distinct_ids": 0,
            "distinct_texts": 0,
            "structurally_ok": 0,
            "pertinent_sabesp": 0,
            "pertinence_review": 0,
            "quarantine": 0,
            "jobs_audited": 0,
            "jobs_not_applicable": "não apurado",
        }

    global_dedupe: dict[str, dict[str, Any]] = {}
    for report in job_reports:
        if report.get("skipped") or not report.get("dedupe_merge"):
            continue
        src = str(report["source"])
        dm = report["dedupe_merge"]
        ca = report.get("csv_audit") or {}
        bucket = source_table.setdefault(src, {})
        bucket["jobs_audited"] = int(bucket.get("jobs_audited") or 0) + 1
        bucket["occurrences"] = int(bucket.get("occurrences") or 0) + int(
            dm.get("occurrences_all_runs") or 0
        )
        bucket["structurally_ok"] = int(bucket.get("structurally_ok") or 0) + int(
            dm.get("structurally_ok") or 0
        )
        bucket["pertinent_sabesp"] = int(bucket.get("pertinent_sabesp") or 0) + int(
            dm.get("pertinent_target_view") or 0
        )
        bucket["pertinence_review"] = int(bucket.get("pertinence_review") or 0) + int(
            dm.get("pertinence_review") or 0
        )
        bucket["quarantine"] = int(bucket.get("quarantine_exclude") or 0) + int(
            dm.get("quarantine_exclude") or 0
        )
        if ca.get("distinct_ids") is not None:
            bucket["distinct_ids"] = int(bucket.get("distinct_ids") or 0) + int(
                ca.get("distinct_ids") or 0
            )
        if ca.get("distinct_text_sha256") is not None:
            bucket["distinct_texts"] = int(bucket.get("distinct_texts") or 0) + int(
                ca.get("distinct_text_sha256") or 0
            )
        bucket["jobs_not_applicable"] = None

        path = resolve_run_csv(
            campaign_id=_CAMPAIGN,
            run_id=str(report["canonical_run_id"]),
            source=src,
        )
        if path.is_file():
            try:
                for row in read_csv(path):
                    key = f"{src}::{dedupe_key(row) or row.get('id')}"
                    global_dedupe[key] = {
                        "source": src,
                        "job_id": report["job_id"],
                        "run_id": report["canonical_run_id"],
                    }
            except OSError:
                pass

    for src in sources:
        if source_table[src]["jobs_audited"] == 0:
            source_table[src]["jobs_not_applicable"] = "não apurado"

    payload = {
        "schema_version": "full_recollection_inventory_v1",
        "generated_at": generated_at,
        "timezone": "America/Sao_Paulo",
        "campaign_id": _CAMPAIGN,
        "collection_round": collection_round,
        "temporal_cut_note": "Janela por job clipada ao backlog; corte operacional 2026-12-07",
        "sources_expected": list(sources),
        "manifest_runs_indexed": len(manifest_runs),
        "running_jobs_excluded": sorted(running_jobs),
        "jobs": job_reports,
        "by_source": source_table,
        "global_distinct_dedupe_keys": len(global_dedupe),
        "provenance": {
            "backlog": backlog_path.relative_to(PROJECT_ROOT).as_posix()
            if backlog_path and backlog_path.is_file()
            else None,
            "manifest_filter": f"run_manifest.collection_round=={collection_round}",
        },
    }
    return payload


def build_summary(payload: dict[str, Any]) -> dict[str, Any]:
    by_source = payload.get("by_source") or {}
    totals = Counter()
    for row in by_source.values():
        for key in (
            "occurrences",
            "distinct_ids",
            "distinct_texts",
            "structurally_ok",
            "pertinent_sabesp",
            "pertinence_review",
            "quarantine",
        ):
            totals[key] += int(row.get(key) or 0)
    return {
        "schema_version": "full_recollection_inventory_summary_v1",
        "generated_at": payload.get("generated_at"),
        "collection_round": payload.get("collection_round"),
        "sources_with_jobs_audited": sum(
            1 for r in by_source.values() if int(r.get("jobs_audited") or 0) > 0
        ),
        "totals": dict(totals),
        "by_source": by_source,
        "global_distinct_dedupe_keys": payload.get("global_distinct_dedupe_keys"),
        "inventory_sha256": hashlib.sha256(
            json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()
        ).hexdigest(),
    }


def render_quality_report_md(payload: dict[str, Any], *, wave: str = "B.15") -> str:
    summary = build_summary(payload)
    lines = [
        f"# Relatório de qualidade — recoleta `{payload.get('collection_round')}` ({wave})",
        "",
        f"Gerado em: {payload.get('generated_at')} ({payload.get('timezone')}).",
        "",
        "## Tabela por fonte (14 canais)",
        "",
        "| Fonte | Ocorrências | IDs distintos | Textos distintos | Íntegros | Pertinentes Sabesp | Revisão | Quarentena |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for src in payload.get("sources_expected") or []:
        row = (payload.get("by_source") or {}).get(src) or {}
        if row.get("jobs_not_applicable"):
            lines.append(
                f"| {src} | — | — | — | — | — | — | — |"
            )
            continue
        lines.append(
            f"| {src} | {row.get('occurrences', 0)} | {row.get('distinct_ids', 0)} | "
            f"{row.get('distinct_texts', 0)} | {row.get('structurally_ok', 0)} | "
            f"{row.get('pertinent_sabesp', 0)} | {row.get('pertinence_review', 0)} | "
            f"{row.get('quarantine', 0)} |"
        )
    lines.extend(
        [
            "",
            "## Totais",
            "",
            f"- Chaves dedupe globais (canônicas): {summary.get('global_distinct_dedupe_keys')}",
            f"- Runs com manifesto na rodada: {payload.get('manifest_runs_indexed')}",
            f"- Jobs em execução excluídos: {len(payload.get('running_jobs_excluded') or [])}",
            "",
            "## Errata inventário B.14",
            "",
            "O arquivo `benchmark_inventory_individual_b14_20261208.json` reflete o benchmark "
            "de desenvolvimento (214 registros em runs históricas), **não** o acumulado da recoleta "
            "`full_recollection_b11`.",
            "",
        ]
    )
    return "\n".join(lines)