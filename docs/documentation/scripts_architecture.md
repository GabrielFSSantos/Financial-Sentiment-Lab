# Arquitetura de scripts (L2)

## Interface pública (`scripts/`)

| Script | Função |
| --- | --- |
| `setup_env.sh` | Ambiente Python e assets |
| `audit_project.sh` | Gate local do repositório |
| `run_collection.sh` | Delega a `python -m modules.scrapers.cli.collect_matrix` |
| `run_experiment.sh` | Experimentos |
| `run_research.sh` | Avaliação research |
| `run_dashboard.sh` | Dashboard |
| `run_service.sh` | Serviço auxiliar (se habilitado) |
| `campaigns/iti_v2.sh` | Campanha ITI-v2 documentada |
| `campaigns/classifier_eval_pt.sh` | κ classificador × rótulos |

Coleta explícita (sem promover corpus):

```bash
./scripts/run_collection.sh \
  --config configs/campaigns/sabesp_expansao_2026/campaign.yaml \
  --run-id minha_coleta --dry-run
```

## Utilitários por módulo (`modules/<módulo>/scripts/`)

| Caminho | Função |
| --- | --- |
| `modules/scrapers/scripts/` | Coleta, benchmark editorial, sentinelas, piloto mensal |
| `modules/datasets/scripts/` | `fetch.sh`, `audit_corpus_integral.py` |
| `modules/experiment/scripts/` | `iti_v2_pin_env.sh` (lock de env) |
| `modules/models/scripts/`, `modules/market/scripts/` | `fetch.sh` |

Sentinelas (acesso direto):

```bash
./venv/bin/python modules/scrapers/scripts/validate_sentinels.py \
  --out outputs/campaigns/sabesp_expansao_2026/scrape/sentinel_validate.json
```

## Migração de caminhos (2026-12)

| Antigo | Novo |
| --- | --- |
| `scripts/audit_corpus_integral.py` | `modules/datasets/scripts/audit_corpus_integral.py` |
| `scripts/benchmark_extraction.py` | `modules/scrapers/scripts/benchmark_extraction.py` |
| `scripts/benchmark_five_portals.py` | `modules/scrapers/scripts/benchmark_five_portals.py` |
| `scripts/benchmark_editorial_real.py` | `modules/scrapers/scripts/benchmark_editorial_real.py` |
| `scripts/run_expansion_pilot_months.py` | `modules/scrapers/scripts/run_expansion_pilot_months.py` |
| `scripts/validate_sentinels.py` | `modules/scrapers/scripts/validate_sentinels.py` |
| `scripts/close_sabesp_scraper_validation.sh` | orquestração movida para ambiente formation privado |
| `scripts/campaigns/iti_v2_gate_local.sh` | gate estendido (SDumont) no ambiente formation privado |
| `scripts/campaigns/iti_v2_pin_env.sh` | `modules/experiment/scripts/iti_v2_pin_env.sh` |

Orquestrações de mestrado e fechamentos históricos ficam na harness privada; o L2 permanece clonável sem ela.

## Orquestrações privadas

Fechamentos de validação histórica e gates estendidos de HPC não ficam no L2; o repositório público expõe apenas benchmarks reutilizáveis e CLIs testáveis.