# Validação técnica das fontes — Onda B.12 (2026-12-07)

Rodada: `full_recollection_b11` · revisão operacional: `b12_20261207` · corte: `2026-12-07`.

Testes live autorizados executados nesta sessão; descoberta Drupal/sitemap Agência Brasil reproduzida via `discover_links_with_report`.

## Estado resumido (14 fontes)

| Fonte | Teste real | Descoberta histórica | Extração | Correção B.12 | Estado técnico | Limitação |
|---|---|---|---|---|---|---|
| agencia_brasil | Sim (rede) | Falha | Sentinela 2026 OK (URL direta) | `sitemap_supplement` ligado ao fluxo Drupal | Em diagnóstico | Busca por `search_api_fulltext` nas editorias retorna listagem recente, não resultado de busca; busca no site é JS (`#pesquisa-ebc`) |
| agencia_publica | Não nesta sessão | — | — | — | Ainda não testada | — |
| g1_economia | Não nesta sessão | — | — | — | Ainda não testada | Playwright |
| valor | Não nesta sessão | — | — | — | Ainda não testada | Paywall / Playwright |
| midia_ninja | Não nesta sessão | — | — | — | Ainda não testada | — |
| sabesp_noticias | Coleta enfileirada | — | — | — | Pendente execução | — |
| sabesp_ri | Runs B.11 auditadas | Parcial MZIQ | PDFs elegíveis em Q2/2022 | Metadados de run (B.12) | Tecnicamente validada com limitações | Q3/2022 sem candidatos verificados na 1ª tentativa |
| arsesp | Não nesta sessão | — | — | — | Ainda não testada | Registry vs rotas |
| cetesb | Não nesta sessão | — | — | — | Ainda não testada | — |
| mp_sp | Não nesta sessão | — | — | — | Ainda não testada | — |
| infomoney | Coleta ativa + live smoke | API WP (expansion) | Em execução 2022-Q2 | Live test alinhado à config expansion | Em validação | Janela do smoke live ajustada para mar/2024 |
| money_times | Não nesta sessão | — | — | — | Histórico 2023 (diagnóstico) | — |
| exame | Não nesta sessão | — | — | Sentinela recuperação direta | Parcial | Descoberta histórica pendente |
| cvm_ipe | Runs B.11 referência | Catálogo CNPJ | PDFs | — | Continuação priorizada | Sidecar vs índice |

## Agência Brasil — evidência de teste

- `drupal_fulltext` em `/economia?search_api_fulltext=Sabesp`: 14 links `/noticia/` na página, todos fora da janela histórica (listagem de dez/2026).
- Sitemap paginado: 80 URLs com “sabesp” no slug, majoritariamente pré-2022; nenhuma com ano ≥2022 no path no índice atual.
- Após B.12, `sitemap_supplement` passa a ser mesclado também no fluxo Drupal (19 hits na janela 2023 com filtro de data, sem garantia de pertinência).

## Recoleta — progresso instantâneo

| Estado | Valor |
|---|---:|
| Jobs planejados | 266 |
| Exited (B.11) | 2 (`sabesp_ri` 2022-Q2/Q3) |
| Supervisor ativo | 1 job `infomoney::2022-Q2` |
| Enfileirados | 263 |
| Células nominais (matriz exclusiva) | 784 |

Matriz exclusiva: `docs/research_trail/global_coverage_matrix_b12_recoleta_20261207.json`.