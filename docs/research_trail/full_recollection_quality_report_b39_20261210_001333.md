# Relatório de qualidade — recoleta `full_recollection_b11` (B.39)

Gerado em: 2026-12-10T00:13:33.921962-03:00 (America/Sao_Paulo).
Versão das regras: `recollection_inventory_b37_20261210`.

## Tabela por fonte (14 canais)

| Fonte | Ocorrências | IDs distintos | Textos distintos | Íntegros (básico) | Comprovados | Pertinentes | Revisão | Excl. outra ent. | Quarentena doc. |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| g1_economia | 1433 | 1433 | 1433 | 1433 | 1433 | 1348 | 19 | 66 | 0 |
| infomoney | 1055 | 1055 | 1054 | 1055 | 1055 | 1014 | 21 | 1 | 0 |
| money_times | 987 | 987 | 987 | 987 | 987 | 942 | 13 | 1 | 0 |
| valor | 800 | 800 | 800 | 800 | 800 | 739 | 31 | 24 | 0 |
| exame | 685 | 685 | 685 | 685 | 685 | 638 | 31 | 3 | 0 |
| agencia_brasil | 17 | 13 | 13 | 13 | 13 | 13 | 0 | 0 | 0 |
| midia_ninja | 29 | 29 | 29 | 29 | 29 | 28 | 1 | 0 | 0 |
| agencia_publica | 20 | 20 | 20 | 20 | 20 | 20 | 0 | 0 | 0 |
| sabesp_noticias | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| sabesp_ri | 222 | 215 | 215 | 215 | 215 | 215 | 0 | 0 | 0 |
| arsesp | 5 | 5 | 5 | 5 | 5 | 5 | 0 | 0 | 0 |
| cetesb | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| mp_sp | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| cvm_ipe | 897 | 897 | 885 | 897 | 896 | 811 | 86 | 0 | 0 |

## Universos globais (não somar por trimestre)

- Ocorrências em jobs auditados: 6150
- IDs distintos globais: 6139
- Chaves dedupe globais: 6139
- Textos distintos (SHA-256): 5997
- Integridade comprovada (jobs): 6138

## Errata B.15

Contagens `distinct_ids`/`distinct_texts` somadas por trimestre no B.15 superestimavam unicidade global; exclusões `other_entity_primary` não apareciam na coluna quarentena.

## Errata inventário B.14 (benchmark)

O arquivo `benchmark_inventory_individual_b14_20261208.json` reflete o benchmark de desenvolvimento (214 registros), **não** a recoleta `full_recollection_b11`.

## Errata métricas CVM (B.25)

Em `cvm_ipe`, a coluna **Comprovados** conta documentos com sidecar PDF íntegro (p.ex. 896); **Pertinentes** aplica o filtro de alvo Sabesp na visão de campanha (p.ex. 811). A diferença é pertinência, não falha de sidecar. O documento 984465 depende de OCR (`tesseract`) quando o texto não está no sidecar.

