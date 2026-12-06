# Campanhas, reconciliação e corpus candidato

## Campanhas de scraper

- Template: `configs/campaigns/_template/campaign.yaml`
- Validação: `configs/campaigns/sabesp_scraper_validation/campaign.yaml`
- Expansão (DR-038): `configs/campaigns/sabesp_expansao_2026/campaign.yaml` + `configs/scrapers_expansion.yaml`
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
Fechamento histórico `sabesp_validation_20261201`: matriz + benchmarks em `modules/scrapers/scripts/` + `modules.datasets` (ver [scripts_architecture.md](scripts_architecture.md)).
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

### Números científicos (estado atual — dez/2026)

| Objeto | Qtd |
|--------|-----|
| Histórico strict | 1.254 |
| **Corpus oficial v2** (release ativa) | **576** (`corpus_official_v2.csv`; manifesto `corpus_official_manifest_v2.json`) |
| População de anotação | **475** (`population_manifest_20261202.json`) |
| Amostra anotação | **120** (`sampling_manifest_OFFICIAL_20261202_DEFINITIVE.json`) |
| Incrementais no build final | 75 |
| Deduplicação de conteúdo na promoção | 1 (ex.: `infomoney_21b448deba36`) |

**Referência histórica (v1 / pré-promoção v2):** corpus oficial congelado **502**; população **401**; candidato consolidado do build final **576** antes da troca de release.

Benchmark sintético ≠ validação integral dos portais; ver `benchmark_editorial_real.json`.

## Benchmark editorial

```bash
./venv/bin/python modules/scrapers/scripts/benchmark_five_portals.py
```

Relatório: `outputs/campaigns/sabesp_scraper_validation/benchmark_editorial.json`