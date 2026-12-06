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


def _load_csv_index() -> dict[str, dict[str, str]]:
    index: dict[str, dict[str, str]] = {}
    base = PROJECT_ROOT / "data/campaigns/sabesp_expansao_2026/scrapers/runs"
    try:
        csv.field_size_limit(min(sys.maxsize, 10_000_000))
    except OverflowError:
        csv.field_size_limit(10_000_000)
    for csv_path in base.glob("*/raw/*.csv"):
        with csv_path.open(encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                rid = row.get("id")
                if rid:
                    index[rid] = row
    return index


def _body_preview(text: str, limit: int = 1200) -> str:
    text = (text or "").strip()
    if len(text) <= limit:
        return text
    return text[:limit] + "\n\n[… truncado para exibição; texto integral no CSV da run]"


def _render_task(task: dict, row: dict | None) -> str:
    body = _body_preview((row or {}).get("noticia", ""))
    url = html.escape(task.get("url") or (row or {}).get("url") or "")
    titulo = html.escape((row or {}).get("titulo") or "")
    return f"""
    <section class="task" id="{html.escape(task['id'])}">
      <h2>{html.escape(task['id'])} — {html.escape(task.get('source',''))}</h2>
      <p><a href="{url}" target="_blank" rel="noopener">{url}</a></p>
      <p><strong>Título:</strong> {titulo}</p>
      <p><strong>Lote:</strong> {html.escape(task.get('batch',''))}</p>
      <pre class="body">{html.escape(body)}</pre>
      <form data-task-id="{html.escape(task['id'])}">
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
        default="outputs/human_review/instrument_20261210",
        type=Path,
    )
    parser.add_argument(
        "--manifest-out",
        default="docs/research_trail/human_review_instrument_manifest_20261210.json",
        type=Path,
    )
    args = parser.parse_args()

    pkg = json.loads((PROJECT_ROOT / args.package).read_text(encoding="utf-8"))
    exame = json.loads((PROJECT_ROOT / args.exame_audit).read_text(encoding="utf-8"))
    exame_by_id = {r["id"]: r for r in exame.get("records") or []}
    csv_index = _load_csv_index()

    batches: dict[str, list[dict]] = {"lote_1_prioridade": [], "lote_2_exame_baixo_risco": []}
    for task in pkg.get("tasks") or []:
        tid = task["id"]
        enriched = dict(task)
        if tid in exame_by_id:
            enriched["batch"] = (
                "lote_1_prioridade"
                if exame_by_id[tid].get("triage_status") == "high_risk_assisted_review"
                or exame_by_id[tid].get("triage_status") == "pertinence_weak"
                else "lote_2_exame_baixo_risco"
            )
        elif task.get("source") in {"midia_ninja", "agencia_publica"}:
            enriched["batch"] = "lote_1_prioridade"
        else:
            enriched["batch"] = "lote_2_exame_baixo_risco"
        batches[enriched["batch"]].append(enriched)

    out_dir = PROJECT_ROOT / args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    sections = []
    for batch_name in ("lote_1_prioridade", "lote_2_exame_baixo_risco"):
        sections.append(f"<h1>{batch_name}</h1>")
        for task in batches[batch_name]:
            sections.append(_render_task(task, csv_index.get(task["id"])))

    page = f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
  <meta charset="utf-8" />
  <title>Revisão humana — benchmark Sabesp expansão</title>
  <style>
    body {{ font-family: system-ui, sans-serif; max-width: 920px; margin: 2rem auto; padding: 0 1rem; }}
    .task {{ border: 1px solid #ccc; margin: 1.5rem 0; padding: 1rem; border-radius: 8px; }}
  pre.body {{ white-space: pre-wrap; background: #f6f6f6; padding: 0.75rem; max-height: 320px; overflow: auto; }}
  form label {{ display: block; margin: 0.5rem 0; }}
  </style>
  <script>
  function exportResponses() {{
    const rows = [];
    document.querySelectorAll('form[data-task-id]').forEach(form => {{
      const data = {{ id: form.dataset.taskId }};
      new FormData(form).forEach((v,k) => data[k]=v);
      rows.push(data);
    }});
    const blob = new Blob([JSON.stringify(rows, null, 2)], {{type:'application/json'}});
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = 'human_review_responses.json';
    a.click();
  }}
  </script>
</head>
<body>
  <h1>Instrumento de revisão humana (benchmark)</h1>
  <p>Não é julgamento de sentimento. Exporte respostas com o botão abaixo.</p>
  <button type="button" onclick="exportResponses()">Exportar respostas JSON</button>
  {''.join(sections)}
</body>
</html>"""
    index_path = out_dir / "index.html"
    index_path.write_text(page, encoding="utf-8")

    manifest = {
        "schema_version": "human_review_instrument_manifest_v1",
        "generated_at": datetime.now(ZoneInfo("America/Sao_Paulo")).isoformat(),
        "instrument_path": index_path.relative_to(PROJECT_ROOT).as_posix(),
        "open_command": f"xdg-open {index_path}",
        "batches": {k: len(v) for k, v in batches.items()},
        "package_sha256": hashlib.sha256((PROJECT_ROOT / args.package).read_bytes()).hexdigest(),
        "export": "Botão na página → human_review_responses.json",
    }
    args.manifest_out.parent.mkdir(parents=True, exist_ok=True)
    (PROJECT_ROOT / args.manifest_out).write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(index_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())