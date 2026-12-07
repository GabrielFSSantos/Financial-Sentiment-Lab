"""Instrumento HTML local para revisão humana do benchmark."""

from __future__ import annotations

import argparse
import csv
import hashlib
import html
import json
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from modules.scrapers import PROJECT_ROOT
from modules.scrapers.human_review.contracts import (
    BINDING_USABLE,
    IMMUTABLE_EXPORT_KEYS,
    TASK_CONTRACTS,
    task_kind_for,
)

_INSTRUMENT_VERSION = "human_review_instrument_v5_b10"
_PROTOCOL_VERSION = "benchmark_human_review_protocol_v1"


def _text_sha256(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


def _load_inventory_by_id(path: Path) -> dict[str, dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    out: dict[str, dict] = {}
    for row in (data.get("development") or []) + (data.get("acceptance_candidates") or []):
        rid = row.get("id")
        if rid:
            out[str(rid)] = row
    return out


def _load_capture_index(*, allowed_runs: set[str]) -> dict[str, dict[str, str]]:
    """Índice por chave exata id|run|text_sha — sem fallback por ID."""
    index: dict[str, dict[str, str]] = {}
    base = PROJECT_ROOT / "data/campaigns/sabesp_expansao_2026/scrapers/runs"
    try:
        csv.field_size_limit(min(sys.maxsize, 10_000_000))
    except OverflowError:
        csv.field_size_limit(10_000_000)
    for csv_path in base.glob("*/raw/*.csv"):
        run_id = csv_path.parts[-3]
        if run_id not in allowed_runs:
            continue
        with csv_path.open(encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                rid = row.get("id")
                if not rid:
                    continue
                body = row.get("noticia") or ""
                tsha = _text_sha256(body)
                row = dict(row)
                row["_run_id"] = run_id
                row["_capture_path"] = csv_path.relative_to(PROJECT_ROOT).as_posix()
                row["_text_sha256"] = tsha
                key = f"{rid}|{run_id}|{tsha}"
                index[key] = row
    return index


def _text_sha_for_id_run(index: dict[str, dict[str, str]], rid: str, run_id: str) -> str | None:
    matches = [row for key, row in index.items() if key.startswith(f"{rid}|{run_id}|")]
    if len(matches) == 1:
        return str(matches[0].get("_text_sha256") or "") or None
    return None


def _text_sha_from_cvm_sidecar(record_id: str, run_id: str) -> str | None:
    sidecar = (
        PROJECT_ROOT
        / f"outputs/campaigns/sabesp_expansao_2026/scrape/meta/runs/{run_id}/cvm_ipe_document_meta.jsonl"
    )
    if not sidecar.is_file():
        return None
    for line in sidecar.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if str(row.get("record_id") or "") == record_id:
            sha = str(row.get("text_sha256") or "").strip()
            return sha or None
        quarantine_id = f"quarantine_{record_id.removeprefix('cvm_ipe_')}"
        if str(row.get("record_id") or "") == quarantine_id:
            sha = str(row.get("text_sha256") or "").strip()
            return sha or None
    return None


def _resolve_row(task: dict, index: dict[str, dict[str, str]]) -> tuple[dict | None, str]:
    rid = task["id"]
    run_id = task.get("run_id") or task.get("preferred_run_id")
    ref_sha = task.get("text_sha256")
    if run_id and ref_sha:
        row = index.get(f"{rid}|{run_id}|{ref_sha}")
        if row:
            return row, "exact_frozen_hash"
    side_sha = _text_sha_from_cvm_sidecar(str(rid), str(run_id)) if run_id else None
    if run_id and side_sha:
        row = index.get(f"{rid}|{run_id}|{side_sha}")
        if row:
            return row, "exact_authoritative_evidence"
    if run_id and not ref_sha:
        matches = [row for key, row in index.items() if key.startswith(f"{rid}|{run_id}|")]
        if len(matches) == 1:
            return matches[0], "exact_single_occurrence_unverified"
        if len(matches) > 1:
            return None, "conflicting_binding"
    return None, "missing_capture"


def _render_task(task: dict, row: dict | None, bind_note: str) -> str:
    body = (row or {}).get("noticia", "") or ""
    preview = body[:1200] + ("\n\n[…]" if len(body) > 1200 else "")
    url = html.escape(task.get("url") or (row or {}).get("url") or "")
    titulo = html.escape((row or {}).get("titulo") or task.get("title") or "")
    run_id = html.escape((row or {}).get("_run_id") or task.get("run_id") or "—")
    tsha = html.escape((row or {}).get("_text_sha256") or task.get("text_sha256") or "—")
    ref_body = html.escape(task.get("reference_body") or "— referência não fornecida —")
    task_key = html.escape(task["id"])
    return f"""
    <section class="task" id="{task_key}">
      <h2>{task_key} — {html.escape(task.get('source',''))}</h2>
      <p><a href="{url}" target="_blank" rel="noopener">{url}</a></p>
      <p><strong>Título:</strong> {titulo}</p>
      <p><strong>Lote:</strong> {html.escape(task.get('batch',''))}</p>
      <p><strong>Run:</strong> {run_id} · <strong>text_sha256:</strong> <code>{tsha}</code></p>
      <p><strong>Vínculo:</strong> {html.escape(bind_note)}</p>
      <details open><summary>Prévia recuperada</summary>
      <pre class="body preview">{html.escape(preview)}</pre></details>
      <details><summary>Texto integral recuperado ({len(body)} caracteres)</summary>
      <pre class="body full">{html.escape(body)}</pre></details>
      <details><summary>Referência (se houver)</summary>
      <pre class="body ref">{ref_body}</pre></details>
      <form data-task-id="{task_key}" data-instrument="{_INSTRUMENT_VERSION}" data-task-kind="editorial_standard">
        <input type="hidden" name="task_kind" value="editorial_standard" />
        <input type="hidden" name="run_id" value="{run_id}" data-immutable="1" />
        <input type="hidden" name="text_sha256" value="{tsha}" data-immutable="1" />
        <label>Identidade confirmada
          <select name="identity_confirmed">
            <option value="">—</option>
            <option>sim</option>
            <option>não</option>
            <option>inconclusivo</option>
          </select>
        </label>
        <label>Completude editorial
          <select name="editorial_complete">
            <option value="">—</option>
            <option>completo</option>
            <option>parcial</option>
            <option>indevido</option>
            <option>não avaliável</option>
          </select>
        </label>
        <label>Pertinência substantiva Sabesp
          <select name="pertinence">
            <option value="">—</option>
            <option>substantiva</option>
            <option>incidental</option>
            <option>não pertinente</option>
            <option>não avaliável</option>
          </select>
        </label>
        <label>Acesso
          <select name="access">
            <option value="">—</option>
            <option>público</option>
            <option>restrito</option>
            <option>incerto</option>
          </select>
        </label>
        <label>Data publicação confirmada <input name="date_confirmed" type="date" /></label>
        <label>Problemas <input name="issues" placeholder="truncamento, paywall, …" /></label>
        <label>Observações <textarea name="notes" rows="3"></textarea></label>
        <label>Avaliador <input name="reviewer" /></label>
      </form>
    </section>
    """


def _render_partial_task(task: dict, row: dict | None, bind_note: str) -> str:
    body = (row or {}).get("noticia", "") or ""
    preview = body[:1200] + ("\n\n[…]" if len(body) > 1200 else "")
    url = html.escape(task.get("url") or (row or {}).get("url") or "")
    titulo = html.escape((row or {}).get("titulo") or task.get("title") or "")
    run_id = html.escape((row or {}).get("_run_id") or task.get("run_id") or "—")
    tsha = html.escape((row or {}).get("_text_sha256") or task.get("text_sha256") or "—")
    task_key = html.escape(task["id"])
    return f"""
    <section class="task" id="{task_key}">
      <h2>{task_key} — captura parcial CVM</h2>
      <p><a href="{url}" target="_blank" rel="noopener">{url}</a></p>
      <p><strong>Título:</strong> {titulo}</p>
      <p><strong>Run:</strong> {run_id} · <strong>text_sha256:</strong> <code>{tsha}</code></p>
      <p><strong>Vínculo:</strong> {html.escape(bind_note)}</p>
      <pre class="body preview">{html.escape(preview)}</pre>
      <form data-task-id="{task_key}" data-instrument="{_INSTRUMENT_VERSION}" data-task-kind="cvm_pdf_partial">
        <input type="hidden" name="task_kind" value="cvm_pdf_partial" />
        <input type="hidden" name="run_id" value="{run_id}" data-immutable="1" />
        <input type="hidden" name="text_sha256" value="{tsha}" data-immutable="1" />
        <label>Avaliação da captura parcial
          <select name="partial_capture_assessment" required>
            <option value="">—</option>
            <option value="partial_usable">Parcial utilizável</option>
            <option value="partial_insufficient">Parcial insuficiente</option>
            <option value="reextract_needed">Reextração necessária</option>
            <option value="blocked_missing_source">Fonte ausente</option>
          </select>
        </label>
        <label>Identidade confirmada
          <select name="identity_confirmed">
            <option value="">—</option>
            <option>sim</option>
            <option>não</option>
            <option>inconclusivo</option>
          </select>
        </label>
        <label>Observações <textarea name="notes" rows="3"></textarea></label>
        <label>Avaliador <input name="reviewer" /></label>
      </form>
    </section>
    """


_PARTIAL_CVM = ("cvm_ipe_71551959494c", "cvm_ipe_36149bea1fc0")


def _extra_batches() -> dict[str, list[dict]]:
    """Lotes opcionais a partir de artefatos de família / freeze (sem sentimento)."""
    batches: dict[str, list[dict]] = {
        "lote_3_cvm_ri_familias": [],
        "lote_4_cvm_pdf_parcial": [],
        "lote_5_cvm_reserva_aceitacao": [],
    }
    families_path = PROJECT_ROOT / "docs/research_trail/cvm_ri_document_families_20261209.json"
    if families_path.is_file():
        data = json.loads(families_path.read_text(encoding="utf-8"))
        for fam in (data.get("verified_audit_pairs") or [])[:5]:
            batches["lote_3_cvm_ri_familias"].append(
                {
                    "id": f"family_pair_{fam.get('cvm_id')}_{fam.get('ri_id')}",
                    "task_kind": "cvm_ri_family_pair",
                    "source": "cvm_ri_family",
                    "batch": "lote_3_cvm_ri_familias",
                    "cvm_id": fam.get("cvm_id"),
                    "ri_id": fam.get("ri_id"),
                    "cvm_run_id": "wave_b_provisional_cvm_q1_20261209",
                    "ri_run_id": "wave_b_ri_identity_revalidated_20261206",
                }
            )
    cvm_rev = PROJECT_ROOT / "docs/research_trail/cvm_revalidated_collection_20261210.json"
    if cvm_rev.is_file():
        docs = {d["id"]: d for d in json.loads(cvm_rev.read_text(encoding="utf-8")).get("documents") or []}
        for pid in _PARTIAL_CVM:
            doc = docs.get(pid) or {}
            body_hint = doc.get("documental_len")
            run_partial = "wave_b_provisional_cvm_q1_20261209"
            tsha = doc.get("text_sha256") or _text_sha_from_cvm_sidecar(str(pid), run_partial)
            batches["lote_4_cvm_pdf_parcial"].append(
                {
                    "id": pid,
                    "source": "cvm_ipe",
                    "batch": "lote_4_cvm_pdf_parcial",
                    "url": doc.get("url") or "",
                    "run_id": run_partial,
                    "text_sha256": tsha,
                    "task_kind": "cvm_pdf_partial",
                    "documental_len": body_hint,
                }
            )
    freeze_path = PROJECT_ROOT / "docs/research_trail/benchmark_independent_freeze_cvm_20261210.json"
    if freeze_path.is_file():
        freeze = json.loads(freeze_path.read_text(encoding="utf-8"))
        acceptance_run = str(freeze.get("acceptance_run") or "wave_b_provisional_cvm_q2_20261210")
        for doc in (freeze.get("documents") or []):
            batches["lote_5_cvm_reserva_aceitacao"].append(
                {
                    "id": doc.get("id", ""),
                    "source": "cvm_reserved_acceptance",
                    "batch": "lote_5_cvm_reserva_aceitacao",
                    "url": doc.get("url") or "",
                    "run_id": acceptance_run,
                    "text_sha256": doc.get("text_sha256"),
                }
            )
    return batches


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--package",
        default="docs/research_trail/human_review_package_20261209.json",
        type=Path,
    )
    parser.add_argument(
        "--exame-audit",
        default="docs/research_trail/exame_editorial_audit_20261209.json",
        type=Path,
    )
    parser.add_argument(
        "--inventory",
        default="docs/research_trail/benchmark_inventory_individual_20261210.json",
        type=Path,
    )
    parser.add_argument(
        "--manifest-out",
        default="docs/research_trail/human_review_instrument_manifest_b10_20261207.json",
        type=Path,
    )
    parser.add_argument(
        "--out-dir",
        default="outputs/human_review/instrument_20261207_b10",
        type=Path,
    )
    args = parser.parse_args()

    pkg = json.loads((PROJECT_ROOT / args.package).read_text(encoding="utf-8"))
    exame = json.loads((PROJECT_ROOT / args.exame_audit).read_text(encoding="utf-8"))
    exame_by_id = {r["id"]: r for r in exame.get("records") or []}
    inv_by_id = _load_inventory_by_id(PROJECT_ROOT / args.inventory)
    allowed_runs = {str(r.get("run_id")) for r in inv_by_id.values() if r.get("run_id")}
    runs_root = PROJECT_ROOT / "data/campaigns/sabesp_expansao_2026/scrapers/runs"
    allowed_runs.update(
        {
            "wave_b_ninja_ap_2023",
            "wave_b_provisional_cvm_q1_20261209",
            "wave_b_ri_identity_revalidated_20261206",
            "wave_b_provisional_cvm_q2_20261210",
        }
    )
    csv_index = _load_capture_index(allowed_runs=allowed_runs)

    batches: dict[str, list[dict]] = {
        "lote_1_prioridade": [],
        "lote_2_exame_baixo_risco": [],
    }
    for task in pkg.get("tasks") or []:
        tid = task["id"]
        enriched = dict(task)
        inv = inv_by_id.get(tid) or {}
        if inv.get("run_id"):
            enriched["run_id"] = inv["run_id"]
        if inv.get("text_sha256"):
            enriched["text_sha256"] = inv["text_sha256"]
        if tid in exame_by_id:
            enriched["batch"] = (
                "lote_1_prioridade"
                if exame_by_id[tid].get("triage_status") in {
                    "high_risk_assisted_review",
                    "pertinence_weak",
                }
                else "lote_2_exame_baixo_risco"
            )
        elif task.get("source") in {"midia_ninja", "agencia_publica"}:
            enriched["batch"] = "lote_1_prioridade"
        else:
            enriched["batch"] = "lote_2_exame_baixo_risco"
        batches[enriched["batch"]].append(enriched)

    for name, tasks in _extra_batches().items():
        batches[name] = tasks

    out_dir = PROJECT_ROOT / args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    sections = []
    bind_stats: dict[str, int] = {}
    ready = 0
    blocked = 0
    task_manifest: list[dict] = []
    for batch_name, tasks in batches.items():
        if not tasks:
            continue
        sections.append(f"<h1>{batch_name}</h1>")
        for task in tasks:
            if task.get("task_kind") == "cvm_ri_family_pair":
                c_task = {
                    "id": task["cvm_id"],
                    "run_id": task.get("cvm_run_id"),
                    "text_sha256": task.get("cvm_text_sha256")
                    or _text_sha_for_id_run(
                        csv_index, str(task["cvm_id"]), str(task.get("cvm_run_id"))
                    )
                    or _text_sha_from_cvm_sidecar(
                        str(task["cvm_id"]), str(task.get("cvm_run_id"))
                    ),
                }
                r_task = {
                    "id": task["ri_id"],
                    "run_id": task.get("ri_run_id"),
                    "text_sha256": task.get("ri_text_sha256")
                    or _text_sha_for_id_run(
                        csv_index, str(task["ri_id"]), str(task.get("ri_run_id"))
                    ),
                }
                c_row, c_note = _resolve_row(c_task, csv_index)
                r_row, r_note = _resolve_row(r_task, csv_index)
                note = (
                    "family_binding_ok"
                    if c_note in BINDING_USABLE and r_note in BINDING_USABLE
                    else "family_member_missing"
                )
                bind_stats[note] = bind_stats.get(note, 0) + 1
                c_body = html.escape((c_row or {}).get("noticia") or "")
                r_body = html.escape((r_row or {}).get("noticia") or "")
                tid = html.escape(task["id"])
                sections.append(
                    f'<section class="task" data-task-kind="family">'
                    f"<h2>Família {tid}</h2>"
                    f"<p>Vínculo automático: <code>{html.escape(note)}</code></p>"
                    f"<h3>CVM {html.escape(str(task.get('cvm_id')))}</h3>"
                    f'<pre class="body">{c_body}</pre>'
                    f"<h3>RI {html.escape(str(task.get('ri_id')))}</h3>"
                    f'<pre class="body">{r_body}</pre>'
                    f'<form data-task-id="{tid}">'
                    f'<input type="hidden" name="task_kind" value="cvm_ri_family_pair" />'
                    f'<label>Julgamento da família<select name="family_judgment" required>'
                    f'<option value="">—</option>'
                    f'<option value="same_document">Mesmo documento</option>'
                    f'<option value="mirror">Espelhamento</option>'
                    f'<option value="distinct_versions">Versões distintas</option>'
                    f'<option value="substantive_difference">Diferença substantiva</option>'
                    f'<option value="incorrect_association">Associação incorreta</option>'
                    f'<option value="doubt">Dúvida</option>'
                    f"</select></label>"
                    f'<label>Notas<textarea name="notes" rows="3"></textarea></label>'
                    f"</form></section>"
                )
                bind_state = note if note == "family_binding_ok" else "missing_capture"
                task_manifest.append(
                    {
                        "task_id": task["id"],
                        "task_kind": "cvm_ri_family_pair",
                        "batch": task.get("batch"),
                        "protocol_version": _PROTOCOL_VERSION,
                        "instrument_version": _INSTRUMENT_VERSION,
                        "binding_state": bind_state,
                        "required_fields": ["family_judgment"],
                        "cvm_id": task.get("cvm_id"),
                        "ri_id": task.get("ri_id"),
                        "cvm_run_id": task.get("cvm_run_id"),
                        "ri_run_id": task.get("ri_run_id"),
                        "cvm_binding": c_note,
                        "ri_binding": r_note,
                    }
                )
                if bind_state == "family_binding_ok":
                    ready += 1
                else:
                    blocked += 1
                continue
            row, note = _resolve_row(task, csv_index)
            bind_stats[note] = bind_stats.get(note, 0) + 1
            kind = task_kind_for(task)
            obs_run = (row or {}).get("_run_id") or task.get("run_id")
            obs_sha = (row or {}).get("_text_sha256") or task.get("text_sha256")
            task_manifest.append(
                {
                    "task_id": task["id"],
                    "task_kind": kind,
                    "batch": task.get("batch"),
                    "protocol_version": _PROTOCOL_VERSION,
                    "instrument_version": _INSTRUMENT_VERSION,
                    "record_id": task["id"],
                    "run_id": obs_run,
                    "text_sha256": obs_sha,
                    "binding_state": note,
                    "required_fields": list(TASK_CONTRACTS[kind]["required_fields"]),
                }
            )
            if note in BINDING_USABLE:
                ready += 1
            else:
                blocked += 1
            if kind == "cvm_pdf_partial":
                sections.append(_render_partial_task(task, row, note))
            else:
                sections.append(_render_task(task, row, note))

    storage_key = f"fsl_human_review_{_INSTRUMENT_VERSION}"
    immutable_js = json.dumps(sorted(IMMUTABLE_EXPORT_KEYS | {"task_kind"}))
    page = f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
  <meta charset="utf-8" />
  <title>Revisão humana — benchmark Sabesp expansão</title>
  <style>
    body {{ font-family: system-ui, sans-serif; max-width: 960px; margin: 2rem auto; padding: 0 1rem; }}
    .task {{ border: 1px solid #ccc; margin: 1.5rem 0; padding: 1rem; border-radius: 8px; }}
    pre.body {{ white-space: pre-wrap; background: #f6f6f6; padding: 0.75rem; max-height: 420px; overflow: auto; }}
    form label {{ display: block; margin: 0.5rem 0; }}
  </style>
  <script>
  const STORAGE_KEY = "{storage_key}";
  const IMMUTABLE = new Set({immutable_js});
  const INSTRUMENT = "{_INSTRUMENT_VERSION}";
  const PROTOCOL = "{_PROTOCOL_VERSION}";
  function loadDrafts() {{
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return;
  let data;
  try {{ data = JSON.parse(raw); }} catch (e) {{ return; }}
    document.querySelectorAll('form[data-task-id]').forEach(form => {{
      const row = data[form.dataset.taskId];
      if (!row) return;
      Object.entries(row).forEach(([k,v]) => {{
        if (IMMUTABLE.has(k)) return;
        const el = form.elements.namedItem(k);
        if (el && !el.dataset.immutable) el.value = v;
      }});
    }});
  }}
  function saveDrafts() {{
    const data = {{}};
    document.querySelectorAll('form[data-task-id]').forEach(form => {{
      const id = form.dataset.taskId;
      data[id] = {{}};
      new FormData(form).forEach((v,k) => data[id][k]=v);
    }});
    localStorage.setItem(STORAGE_KEY, JSON.stringify(data));
  }}
  function exportResponses() {{
    saveDrafts();
    const rows = [];
    document.querySelectorAll('form[data-task-id]').forEach(form => {{
      const data = {{ id: form.dataset.taskId, protocol: "{_PROTOCOL_VERSION}", instrument: "{_INSTRUMENT_VERSION}" }};
      new FormData(form).forEach((v,k) => data[k]=v);
      rows.push(data);
    }});
    const blob = new Blob([JSON.stringify({{responses: rows}}, null, 2)], {{type:'application/json'}});
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = 'human_review_responses.json';
    a.click();
  }}
  function importResponses(ev) {{
    const file = ev.target.files[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => {{
      try {{
        const payload = JSON.parse(reader.result);
        const rows = payload.responses || payload;
        let applied = 0, rejected = 0;
        const map = JSON.parse(localStorage.getItem(STORAGE_KEY) || '{{}}');
        rows.forEach(r => {{
          if (!r.id) {{ rejected++; return; }}
          const form = document.querySelector(`form[data-task-id="${{r.id}}"]`);
          if (!form) {{ rejected++; return; }}
          if (r.protocol && r.protocol !== PROTOCOL) {{ rejected++; return; }}
          if (r.instrument && r.instrument !== INSTRUMENT) {{ rejected++; return; }}
          const tid = form.dataset.taskId;
          map[tid] = map[tid] || {{}};
          Object.entries(r).forEach(([k,v]) => {{
            if (IMMUTABLE.has(k)) return;
            const el = form.elements.namedItem(k);
            if (el && !el.dataset.immutable) {{ el.value = v; map[tid][k] = v; }}
          }});
          applied++;
        }});
        localStorage.setItem(STORAGE_KEY, JSON.stringify(map));
        saveDrafts();
        alert('Importado: ' + applied + ' ok, ' + rejected + ' rejeitados');
      }} catch (e) {{ alert('JSON inválido'); }}
    }};
    reader.readAsText(file);
  }}
  document.addEventListener('DOMContentLoaded', () => {{
    loadDrafts();
    document.querySelectorAll('form[data-task-id]').forEach(f => f.addEventListener('change', saveDrafts));
  }});
  </script>
</head>
<body>
  <h1>Instrumento de revisão humana (benchmark)</h1>
  <p>Não é julgamento de sentimento. Progresso salvo em localStorage ({storage_key}).</p>
  <p>
    <button type="button" onclick="exportResponses()">Exportar respostas JSON</button>
    <label>Reimportar rascunho <input type="file" accept="application/json" onchange="importResponses(event)" /></label>
  </p>
  {''.join(sections)}
</body>
</html>"""
    index_path = out_dir / "index.html"
    index_path.write_text(page, encoding="utf-8")

    manifest = {
        "schema_version": "human_review_instrument_manifest_v3",
        "instrument_version": _INSTRUMENT_VERSION,
        "protocol_version": _PROTOCOL_VERSION,
        "generated_at": datetime.now(ZoneInfo("America/Sao_Paulo")).isoformat(),
        "instrument_path": index_path.relative_to(PROJECT_ROOT).as_posix(),
        "open_command": f"xdg-open {index_path}",
        "batches": {k: len(v) for k, v in batches.items() if v},
        "tasks_ready_exact_binding": ready,
        "tasks_blocked": blocked,
        "binding_stats": bind_stats,
        "tasks": task_manifest,
        "n_tasks": len(task_manifest),
        "package_sha256": hashlib.sha256((PROJECT_ROOT / args.package).read_bytes()).hexdigest(),
        "html_sha256": hashlib.sha256(index_path.read_bytes()).hexdigest(),
        "export": "Exportar JSON com protocol e instrument version; reimportar restaura rascunho",
    }
    args.manifest_out.parent.mkdir(parents=True, exist_ok=True)
    (PROJECT_ROOT / args.manifest_out).write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(index_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())