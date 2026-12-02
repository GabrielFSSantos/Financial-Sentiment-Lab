# Campanhas, reconciliação e corpus candidato

## Campanhas de scraper

- Template: `configs/campaigns/_template/campaign.yaml`
- Validação: `configs/campaigns/sabesp_scraper_validation/campaign.yaml`
- Matriz: `python -m modules.scrapers.cli.collect_matrix --run-id <id>`

## Reconciliação e candidato (sem promoção)

```bash
./venv/bin/python -m modules.datasets reconcile-corpus
./venv/bin/python -m modules.datasets build-candidate-corpus
```

Saída padrão: `data/campaigns/sabesp_scraper_validation/datasets/candidates/corpus_candidate_v1/`

- `corpus_candidate_v1.csv` / `.jsonl`
- `reconcile_inventory.json` (decisões integrais)
- `candidate_manifest.json`
- `quarantine.jsonl` (quando aplicável)

O corpus oficial (`verify-official-corpus`) não é alterado por estes comandos.

## Benchmark editorial

```bash
./venv/bin/python scripts/benchmark_five_portals.py
```

Relatório: `outputs/campaigns/sabesp_scraper_validation/benchmark_editorial.json`