# Relatório de qualidade — recoleta `full_recollection_b11` (B.24)

Gerado em: 2026-12-08T23:56:59.845932-03:00 (America/Sao_Paulo).
Versão das regras: `recollection_inventory_b23_20261208`.

## Tabela por fonte (14 canais)

| Fonte | Ocorrências | IDs distintos | Textos distintos | Íntegros (básico) | Comprovados | Pertinentes | Revisão | Excl. outra ent. | Quarentena doc. |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| g1_economia | 770 | 770 | 770 | 770 | 770 | 701 | 7 | 62 | 0 |
| infomoney | 1055 | 1055 | 1054 | 1055 | 1055 | 1014 | 21 | 1 | 0 |
| money_times | 987 | 987 | 987 | 987 | 987 | 942 | 13 | 1 | 0 |
| valor | 128 | 128 | 128 | 128 | 128 | 122 | 5 | 0 | 0 |
| exame | 685 | 685 | 685 | 685 | 685 | 638 | 31 | 3 | 0 |
| agencia_brasil | — | — | — | — | — | — | — | — | — |
| midia_ninja | 1 | 1 | 1 | 1 | 1 | 1 | 0 | 0 | 0 |
| agencia_publica | 1 | 1 | 1 | 1 | 1 | 1 | 0 | 0 | 0 |
| sabesp_noticias | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| sabesp_ri | 222 | 215 | 215 | 215 | 215 | 215 | 0 | 0 | 0 |
| arsesp | 5 | 5 | 5 | 5 | 5 | 5 | 0 | 0 | 0 |
| cetesb | — | — | — | — | — | — | — | — | — |
| mp_sp | — | — | — | — | — | — | — | — | — |
| cvm_ipe | 897 | 897 | 885 | 897 | 896 | 811 | 86 | 0 | 0 |

## Universos globais (não somar por trimestre)

- Ocorrências em jobs auditados: 4751
- IDs distintos globais: 4744
- Chaves dedupe globais: 4744
- Textos distintos (SHA-256): 4602
- Integridade comprovada (jobs): 4743

## Errata B.15

Contagens `distinct_ids`/`distinct_texts` somadas por trimestre no B.15 superestimavam unicidade global; exclusões `other_entity_primary` não apareciam na coluna quarentena.

## Errata inventário B.14 (benchmark)

O arquivo `benchmark_inventory_individual_b14_20261208.json` reflete o benchmark de desenvolvimento (214 registros), **não** a recoleta `full_recollection_b11`.

