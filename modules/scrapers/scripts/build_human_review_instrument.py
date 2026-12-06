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

_INSTRUMENT_VERSION = "human_review_instrument_v2"
_PROTOCOL_VERSION = "benchmark_human_review_protocol_v1"


def _text_sha256(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


def _load_capture_index() -> dict[str, dict[str, str]]:
    """Índice por chave composta id|run|text_sha; evita última ocorrência arbitrária."""
    index: dict[str, dict[str, str]] = {}
    base = PROJECT_ROOT / "data/campaigns/sabesp_expansao_2026/scrapers/runs"
    try:
        csv.field_size_limit(min(sys.maxsize, 10_000_000))
    except OverflowError:
        csv.field_size_limit(10_000_000)
    for csv_path in base.glob("*/raw/*.csv"):
        run_id = csv_path.parts[-3]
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
                index.setdefault(rid, row)
    return index


def _resolve_row(task: dict, index: dict[str, dict[str, str]]) -> tuple[dict | None, str]:
    rid = task["id"]
    run_id = task.get("run_id") or task.get("preferred_run_id")
    ref_sha = task.get("text_sha256")
    if run_id and ref_sha:
        row = index.get(f"{rid}|{run_id}|{ref_sha}")
        if row:
            return row, "exact"
    if run_id:
        for key, row in index.items():
            if "|" in key and key.startswith(f"{rid}|{run_id}|"):
                return row, "run_match"
    row = index.get(rid)
    if row:
        return row, "id_only_fallback"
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
      <form data-task-id="{task_key}" data-instrument="{_INSTRUMENT_VERSION}">
        <input type="hidden" name="run_id" value="{run_id}" />
        <input type="hidden" name="text_sha256" value="{tsha}" />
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


def _extra_batches() -> dict[str, list[dict]]:
    """Lotes opcionais a partir de artefatos de família / freeze (sem sentimento)."""
    batches: dict[str, list[dict]] = {
        "lote_3_cvm_ri_familias": [],
        "lote_4_cvm_parciais_reserva": [],
    }
    families_path = PROJECT_ROOT / "docs/research_trail/cvm_ri_document_families_20261209.json"
    if families_path.is_file():
        data = json.loads(families_path.read_text(encoding="utf-8"))
        for fam in (data.get("families") or [])[:5]:
            batches["lote_3_cvm_ri_familias"].append(
                {
                    "id": fam.get("family_id", "family_unknown"),
                    "source": "cvm_ri_family",
                    "batch": "lote_3_cvm_ri_familias",
                    "url": fam.get("cvm_url") or "",
                    "run_id": "wave_b_ri_identity_revalidated_20261206",
                }
            )
    freeze_path = PROJECT_ROOT / "docs/research_trail/benchmark_independent_freeze_cvm_20261210.json"
    if freeze_path.is_file():
        freeze = json.loads(freeze_path.read_text(encoding="utf-8"))
        for doc in (freeze.get("documents") or [])[:2]:
            batches["lote_4_cvm_parciais_reserva"].append(
                {
                    "id": doc.get("id", ""),
                    "source": "cvm_reserved_panel",
                    "batch": "lote_4_cvm_parciais_reserva",
                    "url": doc.get("url") or "",
                    "run_id": doc.get("run_id"),
                }
            )
        for doc in (freeze.get("documents") or [])[2:32]:
            batches["lote_4_cvm_parciais_reserva"].append(
                {
                    "id": doc.get("id", ""),
                    "source": "cvm_reserved_acceptance",
                    "batch": "lote_4_cvm_parciais_reserva",
                    "url": doc.get("url") or "",
                    "run_id": doc.get("run_id"),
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
        "--out-dir",
        default="outputs/human_review/instrument_20261211",
        type=Path,
    )
    parser.add_argument(
        "--manifest-out",
        default="docs/research_trail/human_review_instrument_manifest_20261211.json",
        type=Path,
    )
    args = parser.parse_args()

    pkg = json.loads((PROJECT_ROOT / args.package).read_text(encoding="utf-8"))
    exame = json.loads((PROJECT_ROOT / args.exame_audit).read_text(encoding="utf-8"))
    exame_by_id = {r["id"]: r for r in exame.get("records") or []}
    csv_index = _load_capture_index()

    batches: dict[str, list[dict]] = {
        "lote_1_prioridade": [],
        "lote_2_exame_baixo_risco": [],
    }
    for task in pkg.get("tasks") or []:
        tid = task["id"]
        enriched = dict(task)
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
    for batch_name, tasks in batches.items():
        if not tasks:
            continue
        sections.append(f"<h1>{batch_name}</h1>")
        for task in tasks:
            row, note = _resolve_row(task, csv_index)
            bind_stats[note] = bind_stats.get(note, 0) + 1
            sections.append(_render_task(task, row, note))

    storage_key = f"fsl_human_review_{_INSTRUMENT_VERSION}"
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
  function loadDrafts() {{
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return;
  let data;
  try {{ data = JSON.parse(raw); }} catch (e) {{ return; }}
    document.querySelectorAll('form[data-task-id]').forEach(form => {{
      const row = data[form.dataset.taskId];
      if (!row) return;
      Object.entries(row).forEach(([k,v]) => {{
        const el = form.elements.namedItem(k);
        if (el) el.value = v;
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
        const map = {{}};
        rows.forEach(r => {{ if (r.id) map[r.id] = r; }});
        localStorage.setItem(STORAGE_KEY, JSON.stringify(map));
        loadDrafts();
        alert('Importado: ' + rows.length + ' registros');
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
        "schema_version": "human_review_instrument_manifest_v2",
        "instrument_version": _INSTRUMENT_VERSION,
        "protocol_version": _PROTOCOL_VERSION,
        "generated_at": datetime.now(ZoneInfo("America/Sao_Paulo")).isoformat(),
        "instrument_path": index_path.relative_to(PROJECT_ROOT).as_posix(),
        "open_command": f"xdg-open {index_path}",
        "batches": {k: len(v) for k, v in batches.items() if v},
        "binding_stats": bind_stats,
        "package_sha256": hashlib.sha256((PROJECT_ROOT / args.package).read_bytes()).hexdigest(),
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