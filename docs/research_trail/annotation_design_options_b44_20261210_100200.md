# Planejamento amostral complementar (B.44)

**Stamp:** `20261210_100200` · **Baseline candidata:** inventário B.39 · **Amostra DEFINITIVE:** congelada (120)

Este documento é planejamento metodológico — **não** autoriza sorteio, rotulação nem promoção.

## População e unidade

| Elemento | Definição operacional |
|---|---|
| População candidata | 5772 documentos `eligible_proven` (ledger B.43) |
| Unidade amostral | Documento com texto congelado (`frozen_text_sha256`) |
| Unidade informacional (sensibilidade) | Visões V0 / V2 / V3-E (ver proposta B.44) |
| Restrição de exposição | IDs com `blocks_evaluation` no `exposure_registry` (validado B.44) |
| Pertinência | 202 itens em `pertinence_review` — revisão humana futura, separada de sentimento |

## Estratos propostos

1. **Trimestre civil** (coleta `full_recollection_b11`)
2. **Fonte** (14 fontes da campanha)
3. **Tipo documental** (jornalístico, regulatório CVM, RI, operacional)
4. **Comprimento textual** (tercis de `body_length`)

## Cenários A / B / C

### Cenário A — Somente benchmark histórico

| Dimensão | Avaliação |
|---|---|
| Objetivo | Preservar comparação com avaliação exploratória e DEFINITIVE 120 |
| Documentos | ~100 exploratório + 120 DEFINITIVE (parcialmente rotulados na harness) |
| Avaliadores | 3 (desenho planejado) |
| Julgamentos | até 360 (se campanha integral for retomada) |
| Compatibilidade | Alta com histórico; **67 drifts** de corpo na DEFINITIVE exigem adjudicação |
| Risco exposição | Mitigado via registry (98/101 IDs no ledger + 3 holdouts externos documentados) |
| Limitação | Não cobre expansão 2022–2026 integral |

### Cenário B — Benchmark histórico + amostra complementar (recomendado para discussão)

| Dimensão | Avaliação |
|---|---|
| Objetivo | Manter referência histórica e adicionar poder para corpus expandido |
| Documentos complementares | ver tamanhos 120 / 180 / 240 abaixo |
| Representatividade | Estratificação trimestre×fonte; classes raras preservadas por cotas mínimas |
| Custo humano | 3×N julgamentos de sentimento/pertinência conforme protocolo |
| Risco | Exposição fail-closed antes de confirmatório |

### Cenário C — Nova campanha independente

| Dimensão | Avaliação |
|---|---|
| Objetivo | Referência só para corpus expandido |
| Compatibilidade histórica | Baixa — perde continuidade com 67 drifts já identificados |
| Quando considerar | Se adjudicação histórica for inviável |

## Tamanhos preliminares (não aprovados)

| N (documentos) | Julgamentos (3 raters) | Carga orientativa |
|---:|---:|---|
| 120 | 360 | Similar à DEFINITIVE |
| 180 | 540 | +50% cobertura estratos raros |
| 240 | 720 | Maior poder para neutralidade/ambiguidade |

**Dimensionamento estatístico definitivo:** pendente orientador (variância de classes, κ alvo, capacidade humana).

## Adjudicação e abstenção

- Discordância maior que 1 grau → adjudicação por terceiro
- Abstenção permitida quando pertinência ou entidade ambígua
- **Não** usar previsões FinBERT na interface de revisão

## Gates desta onda

- G4 / G5 / G6 permanecem **NO_GO** (sem promoção, rotulação ou experimento confirmatório)