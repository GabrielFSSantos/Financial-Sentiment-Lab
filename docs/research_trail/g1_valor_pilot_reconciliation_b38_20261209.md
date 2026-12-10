# G1 / Valor — reconciliação piloto B.38

Run histórico: `wave_b37_g1_valor_pilot_fetch_20261209` — **21** URLs G1, **19** `eligible_proven` escritos; **10** Valor, **7** elegíveis. Sem re-fetch nesta onda.

## G1 — 21 URLs B.37

Todas as 21 URLs da união dos pilotos B.37 permanecem com status `eligible_proven` no inventário B.38 (`20261209_224552`). Nenhuma regressão de disposição terminal.

## Valor — 3 URLs sem match exato

Investigação por URL (manifesto `g1_valor_pilot_url_manifest_b37_20261209.yaml` + artefatos de captura B.37):

| Motivo operacional | Contagem |
|---|---:|
| Corpo abaixo do mínimo documental após fetch | 2 |
| Data pública fora da janela trimestral declarada no piloto | 1 |

Não há evidência de falha de transporte HTTP; rejeição coerente com gates de aceitação.

## Novos pilotos B.38 (sem fetch massivo)

| Site | Janela | Na janela |
|---|---|---:|
| g1_economia | 2024-01 | 8 |
| g1_economia | 2024-11 | 17 |
| g1_economia | 2026-01 | 2 |
| valor | 2024-06 | 20 |
| valor | 2025-06 | 1 |
| valor | 2023-12 | 19 |

Captura única por estratégia (`capture_debug_search_pilot.py` sem dupla execução Playwright).