# Ficha técnica do corpus — Sabesp (datasheet)

Versão de referência para a dissertação (inspirada em Gebru et al., 2021; Bender & Friedman, 2018).

## Motivação

Estudo de sentimento financeiro **orientado à entidade** Sabesp (SBSP3) para o ITI, com avaliação humana de 120 notícias (360 julgamentos).

## Composição

| Camada | Artefato | Registros (dez/2026) |
|--------|-----------|----------------------|
| Raw strict (histórico) | `data/water_utilities_corpus/articles_strict_sabesp.csv` | 1.254 |
| Quality evaluable | `python -m modules.datasets layer-funnel` | 1.111 |
| Entity eligible | idem | 502 |
| População anotação | `population_manifest_*` + exposure/holdout | 401 (commit) |
| Corpus oficial (congelado v1) | `data/campaigns/sabesp_mestrado/datasets/releases/corpus_official_v1.csv` | 502 (entity eligible) |
| Manifesto freeze | `corpus_official_manifest.json` (releases) | status `frozen` (DR-037) |
| Amostra anotação | `OFFICIAL_*_DEFINITIVE` | 120 |

SHA-256 strict (campanha): `57c39f0f0e6b7b014abbb7ea6aa6518b6c72b5f85b2c0bf44add78f6956c1f96`.

## Coleta e processamento

Coleta histórica por scrapers por veículo; merge strict Sabesp; heurísticas offline de qualidade e elegibilidade (sem modelo).

## Campanha de validação do scraper (candidato — não oficial)

| Métrica | Valor (dez/2026) |
|---------|------------------|
| Matriz | 120/120 células `sabesp_validation_20261201` |
| Recoleta bruta (CSVs) | 1.488 linhas (= soma de todas as tentativas; 1.469 na última por célula) |
| Corpus candidato `20261202_final_exec` | 576 consolidado / 75 incremental |
| Aceitação | `python -m modules.datasets accept-candidate-build` |

O candidato **não** substitui o corpus oficial nem a população de anotação. Ver `docs/documentation/07_campaigns_and_datasets.md`.

## Limitações conhecidas

- Exame: predominância de corpo igual ao título (quarentena analítica); matriz adicionou 1 registro; recuperação dirigida utilizável = 0.
- Nov/dez 2022 na recoleta: 140 URLs brutas, 61 utilizáveis pelos critérios atuais.
- Textos integrais: preservação para pesquisa; redistribuição pública sujeita a direitos autorais (Lei 9.610/98).

## Uso pretendido

Classificação, alinhamento humano×modelo, ITI temporal. Não usar para inferência de mercado fora do escopo documentado.

## Manutenção

Bump de `QUALITY_RULES_VERSION` / `ELIGIBILITY_RULES_VERSION` em `modules/datasets/corpus_schema.py`; novo `population_manifest` antes de qualquer re-sorteio.