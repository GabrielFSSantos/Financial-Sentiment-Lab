# Proposta metodológica — unidade informacional (B.41)

Artefato canônico da onda B.41; complementa `scientific_unit_policy_proposal_b41_20261211_2.md`.

## Resultados empíricos (inventário `20261210_001333`)

| Visão | Unidades | Dias com unidades |
| --- | ---: | ---: |
| V0 | 5772 | 1380 |
| V1 | 5630 | 1372 |
| V2 | 5760 | 1380 |
| V2norm | 5647 | 1351 |
| V3_H | 5642 | 1350 |
| V3_E | 5643 | 1350 |

- **V2norm** reduz artefatos de fuso CVM×RI (129 grupos; 121 normalizados para mesmo dia UTC).
- **V3_H** colapsa 130 pares/grupos de alta confiança heurística; **V3_E** é mais conservadora (+1 unidade vs H).
- Grupo **debêntures** (hash `21f2e9d4…`) permanece **não colapsado** (`possible_metadata_error`).

## Recomendação candidata (não aprovada)

1. Análise primária de sensibilidade estrutural: **V2** e **V2norm**.
2. Robustez de agrupamento informacional: comparar **V3_H** vs **V3_E**.
3. Benchmark histórico: manter trilha **V4**; tratar 15/12/3 IDs ausentes no candidato como `historical_only`.
4. Congelamento do universo candidato: **GO CONDICIONAL** (OCR 984465 opcional; sem promoção oficial).

## Proibições registradas

- Sem seleção por desempenho preditivo.
- Sem promoção automática para `corpus_official` nesta onda.
- ID ausente do manifesto de proteção **não** é tratado como protegido.