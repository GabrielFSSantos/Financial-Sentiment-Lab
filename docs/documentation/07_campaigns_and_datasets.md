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

Build **final** (após matriz encerrada e 120 células): `--phase final` ou `scripts/close_sabesp_scraper_validation.sh`.

A pasta legada `corpus_candidate_v1/` (693 URL-only) é evidência parcial pré-correção.

O corpus oficial (`verify-official-corpus`) não é alterado por estes comandos.

## Benchmark editorial

```bash
./venv/bin/python scripts/benchmark_five_portals.py
```

Relatório: `outputs/campaigns/sabesp_scraper_validation/benchmark_editorial.json`