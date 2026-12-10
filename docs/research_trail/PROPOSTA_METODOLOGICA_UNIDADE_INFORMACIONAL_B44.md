# Proposta metodológica — unidade informacional (B.44)

**Stamp de evidência:** `20261210_100200` · **Baseline documental:** B.43 `20261210_090650` · **Aprovação:** pendente

## 1. Contexto

Dissertação: Índice Temporal Informacional (ITI) aplicado ao caso Sabesp. Corpus expandido (campanha `sabesp_expansao_2026`, rodada `full_recollection_b11`, corte 07/12/2026) com **5772** candidatos materializados e selados na B.43.

## 2. Escopo do caso Sabesp

- 14 fontes, recoleta uniforme; **sem** promoção oficial nesta onda (`promote_automatically: false`)
- Benchmark exploratório e DEFINITIVE 120 preservados; drift textual documentado (67 corpos na DEFINITIVE)

## 3. Documento vs. unidade informacional

| Nível | Definição | Contagem atual |
|---|---|---:|
| Documento (V0) | 1 registro candidato com texto materializado | 5772 |
| Hash textual (V1) | Deduplicação global por `body_sha256` | 5630 |
| Dia + texto (V2) | Colapso por dia civil + hash | 5760 |
| V3-E | Colapso só com evidência E3 | 5772 (0 grupos E3) |

## 4. Evidência CVM/RI e V3-E

- 141 grupos duplicados avaliados; **E3 = 0** após correção B.43 (comportamento conservador desejado)
- AC04 B.44: invariantes independentes impedem colapso sem timestamp em todos os membros

## 5. Política temporal

- UTC vs. horário de Brasília altera `unit_effective_date` nas visões `V2norm_*`
- Data de entrega CVM ≠ instante de divulgação pública — proveniência registrada por membro (artefato `institutional_temporal_provenance_b43`)
- Agregação semanal: alinhamento **W-FRI** mantido

## 6. Política principal candidata (recomendação)

**V2 com dia civil local comprovado** como análise principal, com:

- V0 integral como auditoria
- V1/V3-H exploratórios
- V3-E como sensibilidade conservadora (evidência documental)

*Não aprovado automaticamente.*

## 7. Referência humana e benchmark

- DEFINITIVE: 50 exatos, 67 drifts, 3 ausentes (crosswalk B.43)
- Estratégia recomendada: **cenário B** (benchmark + complementar) — ver `annotation_design_options_b44_20261210_100200.md`
- Transferência automática de rótulos: **proibida**

## 8. Pertinência (202 documentos)

- Instrumento de revisão preparado em `pertinence_review_readiness_b44_20261210_100200.json`
- Separar pertinência substantiva de sentimento

## 9. Pendências documentais

- 33 itens acionáveis reais (fila B.39); **0** sintéticos após B.44
- 32 parsing nativo dependem de runtime PDF (`pdftotext` ausente neste host)
- 1 OCR; protocolo **984465** com identidade de bytes verificável, extração parcial

## 10. Riscos de validade

- Antecipação informacional se data civil incorreta
- Exposição: registry validado; 3 IDs holdout fora do ledger documentados
- Drift histórico sem adjudicação

## 11. Matriz de decisões

| Decisão | Alternativas | Recomendação | Impacto | Aprovação |
|---|---|---|---|---|
| Unidade informacional | V0 / V2 / V3-E | V2 principal + sensibilidades | Agregação ITI | Pendente |
| Dia civil | UTC / local / entrega | Local quando comprovado | Semanas W-FRI | Pendente |
| Republicações | Colapsar / separar | V3-E conservadora | Contagem eventos | Pendente |
| Tipos documentais | Único / estratificado | Estratos na amostra futura | Generalização | Pendente |
| Benchmark | Só histórico / + complementar | Cenário B | Compatibilidade | Pendente |
| Amostra complementar | 120 / 180 / 240 | Discutir capacidade | Custo humano | Pendente |
| Pendências PDF/OCR | Esperar host / SDumont | OCR externo documentado | Integridade corpus | Pendente |

## 12. Schema — registro futuro de decisão (não preencher)

```json
{
  "schema_version": "methodological_decision_record_v1",
  "policy_approved": null,
  "approval_date": null,
  "proposal_version": "PROPOSTA_METODOLOGICA_UNIDADE_INFORMACIONAL_B44.md",
  "baseline_stamp": "20261210_090650",
  "accepted_limitations": [],
  "approver": null,
  "evidence_uri": null
}
```

## 13. Artefatos B.44

- Aceitação: `b44_acceptance_results_20261210_100200.json` (**10/10 PASS** com validadores fortalecidos)
- Proveniência: `source_artifact_provenance_b44_20261210_100200.json`
- Baseline: `baseline_validation_b44_20261210_100200.json` (sem delta material → ledger B.43 reutilizado)