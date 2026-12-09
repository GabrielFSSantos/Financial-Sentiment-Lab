# Revalidação Arsesp — B.30 (2026-12-09)

Run: `wave_cand_full_recollection_b11_arsesp_2022q3_20261207`.

## Causa da exclusão na B.29

1. Sidecars usam `index` (esquema do `PdfExtractResult.to_meta()`), enquanto o validador lia apenas `page_index`.
2. Índices são **1-based** (`1..page_count`), coerentes com `enumerate(reader.pages, start=1)` em `pdf.py`; o validador esperava somente `0..page_count-1`.

## Correção

- Aceitar `index` e `page_index` legado, com rejeição se divergirem.
- Aceitar conjuntos de índices 0-based ou 1-based completos, sem duplicatas.

## Resultado pós-correção (sem recoleta)

| Documento | Estrutura | Integridade comprovada |
|---|---|---|
| 5/5 CSV | `institutional_regulator_document_complete` | `record_id_sidecar_same_run` |

**Candidatos reincluídos:** 5 (visão candidata, `pertinent_proven_only` no job 2022-Q3).

Sem alteração de hashes, sidecars ou CSV.