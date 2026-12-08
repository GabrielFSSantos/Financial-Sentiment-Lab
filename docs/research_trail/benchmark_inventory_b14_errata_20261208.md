# Errata — `benchmark_inventory_individual_b14_20261208.json`

Data: 2026-12-08. Onda: B.15.

O arquivo `docs/research_trail/benchmark_inventory_individual_b14_20261208.json` foi citado no relatório B.14 como inventário da recoleta. **Isso está incorreto.**

## O que o arquivo contém

Inventário **benchmark de desenvolvimento / aceitação prospectiva** (`benchmark_inventory_individual_v2`), montado a partir de `configs/campaigns/sabesp_expansao_2026/benchmark/inventory_sources.yaml`:

| Fonte | Run de referência | Registros |
|---|---|---:|
| cvm_ipe | wave_b_cvm_pipeline_20261206b | 37 |
| sabesp_ri | wave_b_ri_identity_revalidated_20261206 | 6 |
| midia_ninja | wave_b_ninja_ap_2023 | 15 |
| agencia_publica | wave_b_ninja_ap_2023 | 4 |
| exame | pilot_6m_2024h1 | 99 |
| exame | pilot_spread_6m | 53 |

Total nominal: **214** registros distintos no manifesto (não é o acumulado da rodada `full_recollection_b11`).

## Inventário correto da recoleta

Use os artefatos `full_recollection_inventory_b15_*` gerados por:

```bash
./venv/bin/python -m modules.scrapers.scripts.materialize_full_recollection_inventory
```

Filtragem: `run_manifest.collection_round == full_recollection_b11`, jobs `exited` do backlog operacional, deduplicação predecessor/sucessor.

## Preservação

Não remover nem renomear o benchmark B.14; ele permanece válido para desenvolvimento e gates de aceitação independente.