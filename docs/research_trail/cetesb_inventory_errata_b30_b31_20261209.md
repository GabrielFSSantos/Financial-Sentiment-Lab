# Errata inventário B.30 — atribuição CETESB complementar vazio

Data: 2026-12-09 (BRT). Corrigido na onda B.31 (`recollection_inventory_b31_20261209`).

## Sintoma B.30

No inventário `full_recollection_inventory_b30_20261209_132353.json`, **18** jobs `cetesb::*` apareciam com `complementary_only: true` e `lineage_run_ids` apontando para `wave_complementary_cetesb_b29_20261209_114212`, run com CSV **somente cabeçalho** (0 linhas de dados).

Isso inflava a noção de auditoria complementar sem evidência por trimestre.

## Causa

Em `_lineage_runs_for_job`, runs com `backlog_job_id` nulo na linha de linhagem eram associados a **todos** os jobs da mesma `source` (primeiro loop). A correção exige `row.job_id == job_id` explícito. Atribuição multitrimestre complementar continua por `_complementary_run_contributes_to_job` com `allow_missing_date=False`.

## Evidência pós-correção (B.31, mesmo backlog físico)

- `cetesb complementary_only`: **0** jobs (rebuild local sem rematerializar JSON B.30).
- Run vazio não entra mais em `lineage_run_ids` para trimestres sem linhas na janela.

## B.31 operacional CETESB

- Complementar autenticidade: manifesto `complementary_discovery_cetesb_autenticidade_b31.json`, run `wave_complementary_cetesb_autent_b31_20261209` (log `/tmp/fsl-b31-cetesb-autent.log`).
- Recovery Playwright nativo: `cetesb::2025-Q3` — log `/tmp/fsl-b31-cetesb-playwright.log`.