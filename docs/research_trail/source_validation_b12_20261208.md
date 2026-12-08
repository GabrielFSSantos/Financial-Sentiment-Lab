# Validação técnica das fontes — Onda B.12 (2026-12-08)

Rodada: `full_recollection_b11` · revisão operacional: `b12_20261207` · corte: `2026-12-07`.

Evidência live: `source_discovery_live_b12_20261208.json`, sentinelas `outputs/campaigns/sabesp_expansao_2026/scrape/sentinel_validate_b12_20261208.json`, pytest `SCRAPERS_LIVE=1` (4 passed, 1 skipped).

## Estado resumido (14 fontes)

| Fonte | Teste real | Descoberta histórica | Extração | Correção B.12 | Estado técnico | Limitação |
|---|---|---|---|---|---|---|
| agencia_brasil | Sim | Parcial (sitemap+Drupal; listagem recente) | Sentinela OK | `sitemap_supplement` + listing sem filtro URL falso | Em diagnóstico | Busca Drupal não retorna arquivo 2022–23 de forma confiável |
| agencia_publica | Sim | 1 hit mar/2024 API | Não exercida nesta rodada | — | Tecnicamente validada com limitações | WP vazio em jan/2023; depende de janela |
| g1_economia | Sim (Playwright) | 27 hits jan/2023 | Via coleta fila | — | Tecnicamente validada | Busca limitada a 5 páginas |
| valor | Sim (Playwright) | 54 hits mar/2024 | Paywall parcial | — | Tecnicamente validada com limitações | Sem paywall bypass |
| midia_ninja | Sim | 0 nas janelas testadas | — | — | Em diagnóstico | API/RSS sem posts na janela |
| sabesp_noticias | Sim + job fila | 39 links listagem atual | Corrigida (slug/data/listagem) | URL pattern, `listing_skip_url_date_filter`, data da página | Em diagnóstico | Sem paginação histórica na listagem — Q2/2022 não alcançável só pela primeira página |
| sabesp_ri | Run B.11 | MZIQ | PDFs Q2/2022 parcial | — | Tecnicamente validada com limitações | Q3/2022 sem candidatos verificados |
| arsesp | Sim | 2+ hits jan/2023 rotas | PDF/listagem | Registry `route_listing` | Tecnicamente validada com limitações | Playwright nas rotas institucionais |
| cetesb | Sim | 22 hits jan/2023 | Wrappers/PDF | — | Tecnicamente validada com limitações | Fluxo repositório ainda parcial |
| mp_sp | Sim | 0 nas janelas testadas | — | — | Em diagnóstico | Busca institucional sem hits na janela |
| infomoney | Sim + fila | API OK 2024; Q2/2022 discovery_failed na run | Em recoleta | — | Em validação | Volume baixo em 2022 vs 2023 histórico |
| money_times | Sim + fila | API OK | Em recoleta | — | Em validação | — |
| exame | Sim + fila | API OK | Sentinela insight OK | — | Em validação | Templates insight restritos |
| cvm_ipe | Run B.11 | Catálogo CNPJ 43.776.517/0001-80 | PDFs | — | Continuação priorizada | Smoke trimestral vazio sem documentos no intervalo |

## Recoleta — progresso (snapshot 2026-12-08)

| Métrica | Valor |
|---|---:|
| Jobs planejados | 266 |
| Exited | ≥3 (incl. sabesp_ri Q2, jobs jornalísticos Q2 com tentativa) |
| Enfileirados | ~262 |
| Células nominais | 784 |
| Matriz exclusiva | `global_coverage_matrix_b12_recoleta_20261208.json` |

## Próximas ações técnicas

1. Paginação/arquivo Sabesp Notícias para período 2022–2025.
2. MP-SP e Mídia NINJA: ampliar rotas e janelas de diagnóstico.
3. Retomar fila com lotes balanceados por fonte liberada (Playwright: `PLAYWRIGHT_BROWSERS_PATH=$HOME/.cache/ms-playwright`).