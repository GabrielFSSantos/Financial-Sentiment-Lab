# Campanhas ativas

| Pasta | Uso |
|-------|-----|
| [`iti_v2/`](iti_v2/) | Campanha canônica ITI (qualificação) — `./scripts/campaigns/iti_v2.sh` |
| [`trilha_b/`](trilha_b/) | Diagnóstico classificador PT — `./scripts/campaigns/classifier_eval_pt.sh` |
| [`datasets.yaml`](datasets.yaml) | Overlay de datasets (rótulos manuais, pilotos EN) — mesclado em `configs/datasets.yaml` |

| [`sabesp_mestrado/`](sabesp_mestrado/) | Corpus oficial congelado (DR-037) — rotulação 120×3 |
| [`sabesp_scraper_validation/`](sabesp_scraper_validation/) | Recoleta isolada; candidatos sem promoção automática |
| [`sabesp_expansao_2026/`](sabesp_expansao_2026/) | Expansão de fontes e recoleta candidata 2022–2026 (DR-038); sem promoção automática |

Campanhas históricas (Sabesp R0–R9, Marco 2, FNSPID, FinMarBa) foram retiradas do repositório; números e protocolos permanecem em [`docs/research_trail/`](../../docs/research_trail/). Campanhas executáveis ativas: **iti_v2**, **trilha_b**, **sabesp_mestrado** (dados), **sabesp_scraper_validation** (ferramenta).
