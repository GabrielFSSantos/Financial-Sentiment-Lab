# Anotação de sentimento orientada à entidade (notas)

Suporte a DR-013 e DR-023. Prosa da dissertação em cap. metodologia.

## Construtos distintos

| Conceito | Uso neste projeto |
|----------|-------------------|
| Tom linguístico | Não é o alvo principal (cf. Shapiro et al.) |
| Sentimento document-wide | FinBERT-PT-BR baseline aproximado |
| Orientação à empresa (entity) | **Alvo** humano e classificadores ajustados |
| Impacto de mercado realizado | Avaliação temporal separada (ITI) |

## Referências de desenho

- **Yuan et al. (2020):** par empresa, evidência textual.
- **Sinha et al. (2022):** múltiplas entidades na mesma manchete.
- **Cortis et al. (2017):** estratificação temporal/fonte.
- **Malo et al. (2014):** interpretação econômica sob perspectiva do investidor (adaptada à Sabesp).

## FinBERT-PT-BR vs Sabesp

| Aspecto | FinBERT-PT-BR (Santos et al.) | Protocolo Sabesp (proposta) |
|---------|-------------------------------|-----------------------------|
| Alvo explícito | Não separado na inferência | Sabesp fixa |
| Julgamento treino | Implicação financeira / não aplicável | Orientação econ.-financeira à empresa |
| Unidade | Texto | Par notícia–empresa |
| Não aplicável | Fase de anotação do dataset | Campo separado de neutro |

Ver [15_classifier_human_alignment.md](../../documentation/15_classifier_human_alignment.md).