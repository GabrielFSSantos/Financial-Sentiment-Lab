# Auditoria de datas — Agência Brasil (B.35)

Gerado automaticamente em 2026-12-09 (America/Sao_Paulo). Evidência bruta: `agencia_brasil_publication_date_audit_b35_20261209.json`.

## Método

- Fetch HTTP das 9 URLs executáveis dos manifestos `*_agencia_brasil_*_b34.json`.
- Extração de `itemprop="datePublished"` ou texto “Publicado em DD/MM/AAAA”.
- Comparação com `publication_evidence.date_iso` e texto de `limitations`.

## Achados prioritários (B.34 +9)

| URL (resumo) | `date_iso` manifesto | Sinal na página | Ação B.35 |
|---|---|---|---|
| Cantareira maio/2022 | ~~2022-06-02~~ → **2022-06-01** | 01/06/2022 | Corrigido `date_iso` no manifesto `2022q2_b34`; raw CSV ainda reflete fetch B.34 até rerun dirigido |
| Venda Sabesp (política) | 2023-12-07 | 07/12/2023 | `date_iso` correto; limitations ajustada (antes citava 06/12) |
| Demais 7 URLs | alinhadas | confirma `date_iso` | Sem alteração estrutural |

## Conflito limitations vs `date_iso`

Vários manifestos traziam “Publicado em” com desvio de um dia em relação ao `datePublished` estruturado. A regra B.35 (`publication_limitations_conflict_with_date_iso`) sinaliza o caso; a admissão de execução continua exigindo `publication_date` com precisão diária.

## Impacto no inventário

Inventário `20261209_201726` ainda contém a data observada no fetch B.34 para Cantareira. Correção de candidato exige recuperação complementar sucessora auditável — não reaplicada nesta onda para evitar duplicação sem contrato de substituição.