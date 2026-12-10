# Fundamentação bibliográfica — consolidação B.44

Documento para discussão com orientador. Links verificados em 10/12/2026.

---

## Tetlock, Paul C. (2011)

**Referência:** Tetlock, P. C. All the News That's Fit to Reprint: Do Investors React to Stale Information? *The Review of Financial Studies*, 24(5), 1481–1512.

**Link:** https://doi.org/10.1093/rfs/hhq141

| Campo | Conteúdo |
|---|---|
| Problema | Investidores reagem a notícias “stale” (textualmente similares a notícias anteriores)? |
| Dados | Cobertura de notícias e retornos (EUA) |
| Unidade | Notícia / firma / dia |
| Temporalidade | “Staleness” medido por similaridade textual com as 10 notícias anteriores sobre a mesma firma |
| Duplicidade | Central — distingue informação nova vs. republicada |
| Resultado | Retornos respondem menos a notícias stale; reversão subsequentemente |
| Limitações | Mercado e mídia dos EUA; não prescreve política V2/V3-E |
| Sabesp / ITI | **Analogia metodológica:** motiva políticas que não tratam republicações como eventos independentes |
| Decisão sustentada | V3-E conservadora; V2 como sensibilidade por dia civil |
| Diferença | ITI é índice informacional temporal, não event study de retorno |

---

## Lee et al. (2022) — ACL

**Referência:** Lee, K. et al. Deduplicating Training Data Makes Language Models Better. *ACL 2022*.

**Link:** https://aclanthology.org/2022.acl-long.577/

| Campo | Conteúdo |
|---|---|
| Problema | Duplicatas em dados de treino degradam LMs |
| Unidade | Exemplo de treino |
| Duplicidade | Remoção de duplicatas exatas e quase-duplicatas |
| Sabesp / ITI | **Analogia:** deduplicação afeta contagens e agregação temporal; não implica remoção automática no corpus de estudo de caso |
| Decisão | V0 integral + sensibilidades V1/V2 documentadas |

---

## Gebru et al. (2021) — Datasheets

**Referência:** Gebru, T. et al. Datasheets for Datasets. *Communications of the ACM*.

**Link:** https://www.microsoft.com/en-us/research/publication/datasheets-for-datasets/

| Campo | Conteúdo |
|---|---|
| Problema | Documentação insuficiente de datasets |
| Sabesp / ITI | **Evidência direta** para `source_artifact_provenance_b44`, ledger, limitações de coleta |
| Decisão | Proveniência normalizada, gates e limitações explícitas (OCR, orientador) |

---

## MacKinlay (1997) — Event studies

**Referência:** MacKinlay, A. C. Event Studies in Economics and Finance. *Journal of Economic Literature*, 35(1), 13–39.

**Link:** https://www.jstor.org/stable/2729691

| Campo | Conteúdo |
|---|---|
| Problema | Medir impacto de eventos em preços |
| Temporalidade | Data do evento é crítica |
| Sabesp / ITI | **Analogia parcial** para escolha de `unit_effective_date`; ITI não é event study clássico |
| Decisão | Política temporal explícita por visão; W-FRI mantido |

---

## Síntese para a dissertação

| Tipo | Exemplos nesta onda |
|---|---|
| Evidência direta | Datasheets; validação de proveniência |
| Analogia metodológica | Tetlock (stale news); Lee (dedup); MacKinlay (tempo) |
| Decisão operacional | Gates G1–G6, fail-closed exposição |
| Hipótese proposta | V2 + dia civil local como política principal **pendente orientador** |