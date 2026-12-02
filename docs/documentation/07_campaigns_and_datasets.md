# Campanhas, reconciliação e corpus candidato

## Campanhas de scraper

- Template: `configs/campaigns/_template/campaign.yaml`
- Validação: `configs/campaigns/sabesp_scraper_validation/campaign.yaml`
- Matriz: `python -m modules.scrapers.cli.collect_matrix --run-id <id>`

## Reconciliação e candidato (sem promoção)

```bash
./venv/bin/python -m modules.datasets reconcile-corpus
./venv/bin/python -m modules.datasets build-candidate-corpus --phase partial
```

Saída: `data/campaigns/sabesp_scraper_validation/datasets/candidates/<build-id>/`

- `incremental/` — notícias novas ou recuperadas (não substitui histórico no consolidado).
- `consolidated/` — oficial 502 + histórico elegível + novas URLs aceitas.
- `dataset/dataset_candidate_v1.jsonl` — esquema canônico para módulos posteriores.
- `build_manifest.json`, `reconcile_inventory.json`, `decision_ledger.jsonl`, `quarantine.jsonl`.

Build **final** (após matriz encerrada e 120 células):

```bash
./venv/bin/python -m modules.datasets validate-matrix
./scripts/close_sabesp_scraper_validation.sh
```

O script executa: `verify-official-corpus`, validação da matriz, benchmarks (sintético + real), recuperação dirigida Exame (amostra), build `--phase final`, verificação final.

Artefatos adicionais no build: `revisions_parallel.jsonl`, `duplicates_content.jsonl`, `entity_relations/` (quando existir no run).

A pasta legada `corpus_candidate_v1/` (693 URL-only) é evidência parcial pré-correção.

O corpus oficial (`verify-official-corpus`) não é alterado por estes comandos.

## Aceitação final

```bash
./venv/bin/python -m modules.datasets accept-candidate-build --build-id 20261202_final_exec
```

Gera `outputs/campaigns/sabesp_scraper_validation/candidate_acceptance.json` (contagens, hashes, alinhamento CSV/JSONL/dataset, quarentena, ledger, dedupe).

Schema `candidate_acceptance_2` — sidecar `acceptance_sidecar/entity_relations_from_consolidated.jsonl` (não altera o build).

### Números científicos (oficial vs candidato)

| Objeto | Qtd |
|--------|-----|
| Histórico strict | 1.254 |
| Corpus oficial congelado | 502 |
| População anotação | 401 |
| Amostra anotação | 120 |
| Candidato consolidado (build final) | 576 (= 502 − 1 dedupe + 75 incrementais) |
| Crescimento líquido vs oficial | **74** documentos |
| Candidato incremental | 75 |

Benchmark sintético ≠ validação integral dos portais; ver `benchmark_editorial_real.json`.

## Benchmark editorial

```bash
./venv/bin/python scripts/benchmark_five_portals.py
```

Relatório: `outputs/campaigns/sabesp_scraper_validation/benchmark_editorial.json`