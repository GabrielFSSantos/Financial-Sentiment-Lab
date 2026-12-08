# Errata B.18 — recuperação direcionada protocolo CVM 984465

Data: 2026-12-08. Corrigido na onda B.19.

## O que ocorreu

O artefato `cvm_984465_directed_recovery_b18_20261208.json` marcou `directed_eligible: true` com
`extraction_status: partial` e página 23 `scanned_likely`, após regra provisória que aceitava
PDF parcial com uma página digitalizada e ≥200 caracteres.

## Por que é incorreto

Documentos `partial`, `ocr_pending` ou com páginas `scanned_likely` **não** são elegíveis ao
universo candidato — apenas extração `complete` sem páginas digitalizadas pendentes.

## Correção B.19

- Contrato `_directed_eligible()` exige `complete`.
- Sidecar `cvm_ipe_5c5159c52c5a` repassado a `directed_recovery_disposition: recovery_incomplete`.
- Novo relatório de diagnóstico em `cvm_984465_directed_recovery_b19_*.json` (sem sobrescrever B.18).

## OCR

Instalação de `tesseract-ocr`, `poppler-utils` e pacote `por` permanece pré-requisito para
`--enable-ocr --apply` no host WSL (terminal externo; sem `sudo` no Cursor).