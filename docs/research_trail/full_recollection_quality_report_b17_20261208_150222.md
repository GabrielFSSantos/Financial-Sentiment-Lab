# Relatório de qualidade — recoleta `full_recollection_b11` (B.17)

Gerado em: 2026-12-08T15:02:22.178084-03:00 (America/Sao_Paulo).
Versão das regras: `recollection_inventory_b17_20261208`.

## Tabela por fonte (14 canais)

| Fonte | Ocorrências | IDs distintos | Textos distintos | Íntegros (básico) | Comprovados | Pertinentes | Revisão | Excl. outra ent. | Quarentena doc. |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| g1_economia | — | — | — | — | — | — | — | — | — |
| infomoney | 1055 | 1055 | 1054 | 1055 | 1055 | 1014 | 21 | 1 | 0 |
| money_times | 987 | 987 | 987 | 987 | 987 | 942 | 13 | 1 | 0 |
| valor | — | — | — | — | — | — | — | — | — |
| exame | 685 | 685 | 685 | 685 | 685 | 638 | 31 | 3 | 0 |
| agencia_brasil | — | — | — | — | — | — | — | — | — |
| midia_ninja | — | — | — | — | — | — | — | — | — |
| agencia_publica | — | — | — | — | — | — | — | — | — |
| sabesp_noticias | — | — | — | — | — | — | — | — | — |
| sabesp_ri | 7 | 7 | 7 | 7 | 7 | 7 | 0 | 0 | 0 |
| arsesp | — | — | — | — | — | — | — | — | — |
| cetesb | — | — | — | — | — | — | — | — | — |
| mp_sp | — | — | — | — | — | — | — | — | — |
| cvm_ipe | 318 | 318 | 315 | 318 | 318 | 286 | 32 | 0 | 0 |

## Universos globais (não somar por trimestre)

- Ocorrências em jobs auditados: 3052
- IDs distintos globais: 3052
- Chaves dedupe globais: 3052
- Textos distintos (SHA-256): 3041
- Integridade comprovada (jobs): 3052

## Errata B.15

Contagens `distinct_ids`/`distinct_texts` somadas por trimestre no B.15 superestimavam unicidade global; exclusões `other_entity_primary` não apareciam na coluna quarentena.

## Errata inventário B.14 (benchmark)

O arquivo `benchmark_inventory_individual_b14_20261208.json` reflete o benchmark de desenvolvimento (214 registros), **não** a recoleta `full_recollection_b11`.

