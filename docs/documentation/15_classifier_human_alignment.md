# Alinhamento referência humana e classificadores

Registro operacional DR-025. Complementa [14_manual_annotation.md](14_manual_annotation.md).

## FinBERT-PT-BR congelado

- Checkpoint: `lucas-leme/FinBERT-PT-BR` (`configs/models.yaml`).
- Treino descrito em Santos, Bianchi e Costa (2023); dataset HF `Sentiments-FinBERT-PT-BR`.
- Classes: positivo, negativo, neutro; anotação original com categoria não aplicável **fora** do treino supervisionado final.

## Tarefa humana (proposta DR-023)

Orientação econômico-financeira **para a Sabesp** com evidência no texto; não avaliável separado de neutro.

## Representações a comparar (mesmos `news_id`)

1. `text_compose` (título + corpo) — alinhado a κ histórico.
2. Recorte contextual enfatizando menção Sabesp — auditar perda de evidência (tokens).

## LLM abertos (Qwen3-4B)

- Instrução equivalente ao codebook; logits nas classes P/N/Z — sem probabilidades inventadas em texto.
- Calibração só em desenvolvimento (Guo et al.).

## Métricas

Reportar prevalência por conjunto (`exploratory_100`, `test_textual_F2.4`) separadamente; κ humano≠κ humano–modelo.