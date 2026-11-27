# 02 Entrypoints Scripts

## 2. Entrypoints e scripts

```mermaid
flowchart TB
  subgraph scripts [scripts/]
    setup[setup_env.sh --fetch-assets]
    audit[audit_project.sh]
    runExp[run_experiment.sh]
    runRes[run_research.sh]
  end

  subgraph experimentMod [modules/experiment]
    expAssets[config/assets.py]
    expRunner[pipeline/runner.py]
    expLoader[config/loader.py]
    indexing[indexing/*]
  end

  subgraph modelsMod [modules/models]
    mdlLoader[config/loader.py]
    mdlAssets[assets.py]
    registry[registry.py]
    adapters[adapters/bert/*]
  end

  setup --> expAssets
  setup --> mdlAssets
  runExp --> expRunner
  expRunner --> indexing
  expLoader --> mdlLoader
  mdlLoader --> registry
  registry --> adapters
  runRes --> researchCLI[modules.research validate]
```

| Script | Função |
| --- | --- |
| `scripts/setup_env.sh` | Cria `venv/`, instala deps; `--fetch-assets` baixa modelos, datasets e mercado |
| `scripts/audit_project.sh` | Estrutura, YAML, pytest, dry-run |
| `scripts/run_experiment.sh` | Chama `python -m modules.experiment`; use `--experiment-config` e `--run-id` explícitos |
| `scripts/run_research.sh` | Chama `python -m modules.research validate` |
| `scripts/run_dashboard.sh` | Dashboard Streamlit de exploração da pesquisa |
| `modules/scrapers/scripts/scrape.sh` | Wrapper de coleta |
| `modules/scrapers/scripts/build_corpus.sh` | Mescla `raw/` → corpus |
| `modules/market/scripts/fetch.sh` | Wrapper de preços |
| `modules/models/scripts/fetch.sh` | Download isolado de modelos |
| `modules/datasets/scripts/fetch.sh` | Download isolado de datasets |

### Scripts de campanha

Configuração: [`configs/campaigns/README.md`](../../configs/campaigns/README.md) · [`configs/campaigns/iti_v2/README.md`](../../configs/campaigns/iti_v2/README.md).

| Script | Função |
| --- | --- |
| `scripts/campaigns/iti_v2.sh` | ITI-v2: `prepare` → `lock-protocol` → `infer` → `indices` → `evaluate` → `report` → `validate` → `postprocess` |
| `scripts/campaigns/iti_v2_gate_local.sh` | Gate local (smoke + pytest) |
| `scripts/campaigns/iti_v2_sdumont_preflight.sh` | Pré-voo SDumont |
| `scripts/campaigns/classifier_eval_pt.sh` | κ FinBERT × rótulos manuais (PT) |

Exemplos:

```bash
./scripts/campaigns/iti_v2.sh postprocess iti_v2_prod_20261022
./scripts/campaigns/iti_v2.sh validate iti_v2_prod_20261022
```

`postprocess` executa evaluate/report/validate/export-thesis no repo. Exportação de tabelas e figuras LaTeX requer `FSL_LATEX_EXPORT_ROOT` (ver [13_dev_reading_guide.md](13_dev_reading_guide.md)). Números canônicos: [part-04 §4.7](../research_trail/part-04-results.md).

Campanhas históricas (Sabesp R0–R9, pilotos antigos) foram retiradas do repositório; resultados permanecem na trilha §4.

### CLIs `python -m modules.*`

| Módulo | Comandos úteis |
| --- | --- |
| `modules.experiment` | `--dry-run`, `--model`, `--dataset`, `run_id` |
| `modules.research` | `validate`, `check` |
| `modules.models` | `check`, `fetch --model KEY` |
| `modules.datasets` | `check`, `validate`, `fetch` |
| `modules.market` | `check`, fetch via script |
| `modules.scrapers` | subcomandos em `cli/main.py` |
| `modules.evaluation` | campanhas manuais / relatórios |

Detalhe de flags: `--help` em cada módulo; campanhas encapsulam sequências em `scripts/campaigns/`.

### Variáveis de ambiente

| Variável | Efeito |
| --- | --- |
| `SCRAPERS_LIVE=1` | Habilita `pytest` de scrapers com rede/Playwright |
| `TRANSFORMERS_OFFLINE=1` / `HF_HUB_OFFLINE=1` | Inferência offline (padrão em `run_service.sh`) |
| `PYTHONPATH` | Raiz do repo (scripts já exportam) |
| Secrets (API juiz) | `.env` — nunca commitar |

Fluxo completo: [11_end_to_end_flow.md](11_end_to_end_flow.md).

---
