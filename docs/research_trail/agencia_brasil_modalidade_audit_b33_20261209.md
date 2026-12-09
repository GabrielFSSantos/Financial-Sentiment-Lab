# Agência Brasil — complementar 2022–2024 e modalidade (B.33)

## Escopo

Auditoria de cobertura complementar e modalidade **Radioagência vs texto editorial**, sem live nativo sem estratégia nova (critério B.32 mantido).

## Manifestos existentes (não repetidos nesta onda)

| Janela | Manifesto | Run B.31/B.32 | Nota |
|---|---|---|---|
| 2025-Q4 | `complementary_discovery_agencia_brasil_2025q4_b31.json` | — | Cobertura parcial |
| 2026-Q1 | `complementary_discovery_agencia_brasil_2026q1_b31.json` | `wave_complementary_ab_2026q1_b31_20261209` | Texto editorial reajuste Sabesp — apoio Radioagência |

## Lacuna 2022–2024

| Ano | Jobs nativos fila | Complementar versionado | Estado |
|---|---:|---|---|
| 2022 | 4 trimestres `queued` / `discovery_incomplete` após tentativas | Não | Aguarda estratégia complementar por trimestre + prova de modalidade |
| 2023 | 4 | Parcial via waves históricas B.17+ | Revisar player-only vs corpo editorial |
| 2024 | 4 | Parcial `complementary_discovery_agencia_brasil_b28_20261209` | Matriz B.28 — não reexecutar sem delta |

## Radioagência / modalidade

- Evidência B.31: run 2026-Q1 com `body_len>1300` e título editorial — **não** classificar como player-only.
- Critério de aceite futuro: corpo integral + data de publicação comprovada + ticker/empresa substantivo.
- Live nativo `collect_matrix` 2022–2024: **suspenso** até manifesto complementar por trimestre com URLs e evidência `publication_date`.

## Retomada

1. Montar manifestos `complementary_discovery_agencia_brasil_20XXqY_b33.json` com URLs do índice EBC.
2. Executar `run_complementary_campaign_recovery` por trimestre (máx. 4 URLs/lote).
3. Atualizar matriz global pós-inventário B.33.