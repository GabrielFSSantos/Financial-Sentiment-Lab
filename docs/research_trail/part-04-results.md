# Parte 4 — Resultados consolidados Trilha A

*Números extraídos de `outputs/` — fonte de verdade para tabelas desta seção.*

## 4.1 Protocolo

Ver [Parte 2](#parte-2--protocolo-e-critérios-de-progresso). **Núcleo quantitativo da qualificação (out./2026):** campanha ITI-v2 ([§4.7](#47-campanha-iti-out2026)). Duelos semanais R0–R9 (`sabesp_2026`) permanecem **histórico** ([§4.2](#42-resultado-principal-janela-evento)); configs legadas arquivadas fora do repo ativo.

## 4.2 Resultado principal (janela evento)

> **Leitura obrigatória:** os duelos ITI são **exploratórios**, não confirmatórios. Interpretação substantiva do ITI como medida de choque informacional **condiciona-se** à validade do classificador — gate κ falhou (48%, κ=0,163; [§4.4](#44-qualidade-do-classificador)). Não inferir causalidade nem generalização fora da janela evento.

**Janela:** nov/2023–abr/2024 (`saneamento_sabesp_strict_event`, ~465 artigos).

| Run | run_id | Corpus (CSV) | Win rate R1 | Significativas |
|-----|--------|----------------|-------------|----------------|
| **Canônico out/2026** | `sabesp_r1_alpha070` | `data/water_utilities_corpus/articles_strict_sabesp.csv` | **25,0%** (6/24) | **0** |
| Marco 1 (ago/2024, legado) | `sabesp_r1_alpha070` | `data/saneamento_corpus/noticias_strict_sabesp.csv` | 41,7% (10/24) | 2 |
| Sanity corpus 1.254 | `sabesp_gap2023_event_r1_alpha070` | (run histórico) | 41,7% | 2 |
| Filtro roundups | `sabesp_event_r1_filtered` | — | 25,0% | 0 |

**Rodada canônica (qualificação, PC):** re-run local `r1-local-quali` em 21/10/2026, commit `20966dd`, `environment: local`. Replicação HPC (job Slurm **11621573**, `environment: sdumont`) reproduz os **mesmos** duelos (6/24, 0 sig.) sobre o corpus `water_utilities_corpus`; não substitui a linha legada acima.

**Vitórias significativas (somente run legado ago/2024)** — ver `significant_wins_r1_event.md`:

| Horizonte | Baseline | Métrica | Δ | p-value |
|-----------|----------|---------|---|---------|
| 4 sem. | B3 | Pearson | +0,133 | 0,040 |
| 4 sem. | B3 | Spearman | +0,221 | 0,046 |

*Caveat:* 2/24 comparações no run legado — compatível com busca múltipla (§4.5). No corpus atual, nenhuma comparação passa o critério bootstrap.

## 4.3 Robustez (janela expandida)

**Janela:** mai/2022–abr/2024 (`saneamento_sabesp_strict_expanded`).

| Corpus | Artigos | R1 win rate | Δ vs Marco 2 |
|--------|---------|-------------|--------------|
| Marco 2 (sem lacuna 2023) | 1.055 | 20,8% | — |
| Gap 2023 preenchido | **1.254** | **33,3%** | +12,5 pp |

| Run gap 2023 | R0 | R1 |
|--------------|----|----|
| Expandido | 4,2% (1/24) | **33,3%** (8/24) |

**Subperíodos** (`period_breakdown_gap2023.md`):

| Bucket | Semanas | Pearson | Spearman |
|--------|---------|---------|----------|
| `pre_evento_2022` | 25 | −0,148 | −0,110 |
| `interregno_2023q1` | 15 | +0,172 | +0,304 |
| `evento_nov23_abr24` | 50 | −0,030 | +0,054 |

**Leitura:** expandido = teste de limitação (“mais dados ≠ melhor sinal”).

## 4.4 Qualidade do classificador

### 4.4.1 Linha do tempo da anotação manual

| Fase | Período | Artefato | Leitura |
|------|---------|----------|---------|
| **Exploratório** | set.–out./2026 (anotador único) | `data/water_utilities_corpus/manual_labels_100_exploratorio.csv` | Critério simplificado (`rotulo_manual`); métricas abaixo (48%, κ=0,163) referem-se a **esta** fase — benchmark do fluxo, não referência especialista definitiva. |
| **Formal histórica (mestrando)** | out./2026 (pós 06/10) | `manual_labels_100.csv` | `impacto_alvo`, tipologia — diagnóstico FinBERT×mestrando; **não** gold especialista. |
| **Referência humana independente** | em andamento | `annotations_long.csv`, `impacto_alvo_2`+ | Campanha 2026: mesmos 120 `news_id` para três avaliadores (360 julgamentos); consenso DR-016; IAA antes da adjudicação. Créditos: [CONTRIBUTORS.md](../../CONTRIBUTORS.md). |

Decisões: [DR-006](decision-register.md), [DR-012](decision-register.md), [DR-016](decision-register.md).

### 4.4.2 Métricas na rodada exploratória (FinBERT × anotação solo)

| Métrica FinBERT (100 manual) | Valor | Gate |
|------------------------------|-------|------|
| Acurácia | 48% | < 70% |
| Cohen's κ | 0,163 | — |
| F1 macro | 0,42 | — |

**Benchmark literatura vs. corpus local** (não re-executado — números do artigo Santos, Bianchi e Costa, 2023):

| Fonte | Acurácia / F1 | Corpus | Implicação para Trilha A |
|-------|---------------|--------|--------------------------|
| Santos, Bianchi e Costa (2023) — artigo | ~76% / F1 0,73 | Notícias financeiras PT (treino) | Teto teórico se domínio coincidisse |
| FinBERT-PT-BR — **este lab** | 48% / F1 0,42 | Saneamento Sabesp (n=100) | Gate κ falhou — limita interpretação substantiva |
| BERTweet / BERTimbau — controles | 68% / 0,27; 53% / 0,33 | Mesma amostra | κ negativo ou baixo — problema não é só arquitetura |

| Modelo | F1 macro | κ (completa) | κ (focal) |
|--------|----------|--------------|-----------|
| `finbert_ptbr` | 0,42 | 0,163 | 0,217 |
| `bertweet_pt_sentiment` | 0,27 | −0,014 | 0,000 |
| `bertimbau_sentiment` | 0,33 | 0,087 | 0,032 |

### 4.4.3 Métricas na amostra formal (`impacto_alvo`, protocolo 2026-10-07)

Reanotação completa (n=100) em `manual_labels_100.csv`. Bateria: `classifier_eval_pt` + `error_analysis.md` (out./2026).

| Subconjunto | n | Acurácia FinBERT | κ |
|-------------|---|------------------|---|
| Completa | 100 | 50,0% | 0,197 |
| focal_sabesp | 74 | 52,7% | 0,260 |
| roundup_agenda | 26 | 42,3% | −0,032 |

F1 macro FinBERT na formal: 0,45. Gate (70% ou κ≥0,40): **não** atingido.

**Piloto LLM-judge:** 20 `news_id`; saída `outputs/campaigns/llm_judge_pilot/` (Mistral-7B-Instruct, `prompt_v1_quali`). Inferência GPU completa pendente; fluxo validado com saída simulada. IAA humano×humano na campanha 120×3: pendente conclusão dos julgamentos independentes.

**Tipologia de erro** (`error_analysis.md`, n=100):

| Tipologia | n | % |
|-----------|---|---|
| `focal_sabesp` | 74 | 74% |
| `roundup_agenda` | 26 | 26% |

κ sobe levemente no subconjunto focal do FinBERT (0,163 → 0,217), mas permanece abaixo do gate — contaminação de gênero jornalístico explica parte, não tudo, do desempenho fraco. Filtro de roundups no evento (**25,0%**, 0 sig.) confirma que o teto ~41,7% não é só “lixo textual”.

**Relatórios:** `outputs/campaigns/sabesp_2026/manual_label_report.md` · `outputs/campaigns/classifier_eval_pt/comparative_report.md` · `outputs/campaigns/classifier_eval_pt/error_analysis.md`

## 4.5 Limitações

- Evento único (privatização); overlap ~24 semanas (evento) a ~90 (expandido).
- Correlação ≠ causalidade; win rate = ITI vs baselines internos.
- 24 comparações não independentes; 2 sig. compatíveis com busca múltipla.
- Classificador abaixo do gate; roundups ~26% da amostra manual.
- n=100 para κ — instável em classes minoritárias.
- H2, volatilidade, volume, Granger, controles IBOV: **não executados**.

## 4.6 Conclusão operacional

1. **Legado R1 (corpus canônico estrito, histórico):** R1 sobre `articles_strict_sabesp.csv` — **6/24** confrontos favoráveis, **0** significativos no bootstrap (job Slurm 11621573). **Não** é o núcleo quantitativo do manuscrito out./2026; citar como linha histórica (§4.2).
2. **Legado exploratório (ago./2024, `saneamento_corpus/`):** 10/24 e **duas** diferenças nominais significativas — **não** replicado no corpus canônico; tratar como histórico com multiplicidade e corpus distinto (`historical_reconciliation.csv`).
3. Janela ampliada / sanity 1.254: citar apenas como sensibilidade (ex.: 8/24, 33,3%, 0 sig. quando aplicável), nunca como substituto do canônico.
4. **Não** investir em fine-tune/LoRA neste ciclo sem referência humana independente.
5. Campanha ITI executada localmente (out./2026) — ver [§4.7](#47-campanha-iti-out2026); legado R1 permanece linha histórica §4.2.

## 4.7 Campanha ITI (out./2026)

> **Modo:** exploratório (`protocol_lock.json`). **Não** substitui duelos R1 legados nem confirma hipótese. Views `entity_context_v1` (primária) + `document_v1` (ablação); corpus canônico P02 (1 253 artigos na view primária).

> **Auditoria temporal (out./2026):** números que citavam n=204/214 e Δ≈−0,004 referiam-se a alinhamento pré-correção; **obsoletos**.  
> **Junção semanal C05 (26/out.):** merge sinal×mercado por `week_key` (W-FRI), sem sobrescrever `period_end` do mercado; re-run `evaluate`+`report` na mesma run.

| Item | Valor |
|------|--------|
| `run_id` | `iti_v2_prod_20261022` |
| Painel alinhado | 104 semanas (intervalo informacional maio/2022–abr/2024) |
| Teste principal Δρ (ITI-H7 − Soft, h=1) | Δ ≈ **+0,040** · IC95% [−0,127; +0,241] · **p≈0,512** · **n=94** |
| ρ pareado (ITI-H7 / Soft) | ≈ −0,163 / −0,203 |
| Marginal exploratória (ρ ITI-H7, h=1) | n=104 · ρ ≈ −0,145 |
| Família secundária | 8 contrastes + Holm · `table_secondary.csv` |
| Baseline média semanal Soft (exploratório) | `soft_weekly_mean` · Δ ≈ **−0,062** · IC95% [−0,165; +0,060] · **p≈0,340** · **n=94** · fora de Holm · `weekly_mean_baseline_exploratory.json` |
| Registro único | `result_registry.json` |
| Holdout notícias (exploratório) | 199 artigos · `metrics_holdout_contrasts.json` (**n=11** semanas no painel holdout) |
| Artefatos | `outputs/campaigns/iti_v2/iti_v2_prod_20261022/` · `thesis_export/` |
| Replica HPC | Job **11622600** · `iti_v2_sdumont_20261022` · métricas alinhadas ao prod |

**Limites de cobertura (validade):** dias elegíveis no índice seguem o intervalo mínimo–máximo do inventário P02; ausência de matéria em dia elegível entra como \(X_d=0\) com decaimento EWMA. Isso não distingue, por si só, silêncio informacional de lacuna de coleta — manifesto fonte×dia permanece melhoria planejada pós-qualificação.

Reprodução: `./scripts/campaigns/iti_v2.sh postprocess iti_v2_prod_20261022` · aceite: `logs/iti_v2/acceptance_latest.md`. **Citar na tese:** run local; HPC como reprodutibilidade operacional.

## 4.8 Redação da tese

**Figuras sugeridas** (extrair de `outputs/`):

- Série ITI vs retorno h=1: `outputs/sabesp_gap2023_event_r1_alpha070/.../aligned_panel.csv`
- Matriz confusão: `outputs/.../rotulos_manual_pt_100/confusion_matrix.csv`
- Win rate por janela: `gap2023_comparison.md`

**Bibliografia sugerida:** ver [Apêndice E](#apêndice-e--bibliografia-comentada).

## 4.9 Como reproduzir (dev)

Pré-requisitos: `./scripts/setup_env.sh --fetch-assets`, `./scripts/audit_project.sh` verde.

| Etapa | Comando (exemplo) |
| --- | --- |
| Campanha ITI (prepare → inferência → índices → research) | `./scripts/campaigns/iti_v2.sh` — ver `configs/campaigns/iti_v2/README.md` |
| Pós-processamento / export dissertação | `./scripts/campaigns/iti_v2.sh postprocess iti_v2_prod_20261022` |
| κ manual / FinBERT × humano | `./scripts/campaigns/classifier_eval_pt.sh` |
| Trilha B (amostra manual) | `./scripts/campaigns/trilha_b/` (se aplicável) |
| Artefatos ITI canônicos | `outputs/campaigns/iti_v2/iti_v2_prod_20261022/` |
| Duelos R1 legados (histórico) | Requer configs `sabesp_2026` arquivadas — não fazem parte do gate ativo do repo |

YAML ITI: `configs/campaigns/iti_v2/`. Fluxo: [11_end_to_end_flow.md](../documentation/11_end_to_end_flow.md) (seção ITI-v2).

**Não** reexecutar números desta Parte 4 sem registrar novo `run_id` e atualizar tabelas aqui.

---

**Próximo:** [Parte 5 — Lacunas](part-05-gaps.md)
