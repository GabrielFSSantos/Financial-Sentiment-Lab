# Relatório de qualidade — recoleta `full_recollection_b11` (B.30)

Gerado em: 2026-12-09T13:23:54.144534-03:00 (America/Sao_Paulo).
Versão das regras: `recollection_inventory_b30_20261209`.

## Tabela por fonte (14 canais)

| Fonte | Ocorrências | IDs distintos | Textos distintos | Íntegros (básico) | Comprovados | Pertinentes | Revisão | Excl. outra ent. | Quarentena doc. |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| g1_economia | 1433 | 1433 | 1433 | 1433 | 1433 | 1348 | 19 | 66 | 0 |
| infomoney | 1055 | 1055 | 1054 | 1055 | 1055 | 1014 | 21 | 1 | 0 |
| money_times | 987 | 987 | 987 | 987 | 987 | 942 | 13 | 1 | 0 |
| valor | 557 | 557 | 557 | 557 | 557 | 528 | 18 | 6 | 0 |
| exame | 685 | 685 | 685 | 685 | 685 | 638 | 31 | 3 | 0 |
| agencia_brasil | 2 | 2 | 2 | 2 | 2 | 2 | 0 | 0 | 0 |
| midia_ninja | 6 | 6 | 6 | 6 | 6 | 5 | 1 | 0 | 0 |
| agencia_publica | 9 | 9 | 9 | 9 | 9 | 9 | 0 | 0 | 0 |
| sabesp_noticias | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| sabesp_ri | 222 | 215 | 215 | 215 | 215 | 215 | 0 | 0 | 0 |
| arsesp | 5 | 5 | 5 | 5 | 5 | 5 | 0 | 0 | 0 |
| cetesb | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| mp_sp | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| cvm_ipe | 897 | 897 | 885 | 897 | 896 | 811 | 86 | 0 | 0 |

## Universos globais (não somar por trimestre)

- Ocorrências em jobs auditados: 5858
- IDs distintos globais: 5851
- Chaves dedupe globais: 5851
- Textos distintos (SHA-256): 5709
- Integridade comprovada (jobs): 5850

## Errata B.15

Contagens `distinct_ids`/`distinct_texts` somadas por trimestre no B.15 superestimavam unicidade global; exclusões `other_entity_primary` não apareciam na coluna quarentena.

## Errata inventário B.14 (benchmark)

O arquivo `benchmark_inventory_individual_b14_20261208.json` reflete o benchmark de desenvolvimento (214 registros), **não** a recoleta `full_recollection_b11`.

## Errata métricas CVM (B.25)

Em `cvm_ipe`, a coluna **Comprovados** conta documentos com sidecar PDF íntegro (p.ex. 896); **Pertinentes** aplica o filtro de alvo Sabesp na visão de campanha (p.ex. 811). A diferença é pertinência, não falha de sidecar. O documento 984465 depende de OCR (`tesseract`) quando o texto não está no sidecar.

