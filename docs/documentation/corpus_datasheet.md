# Ficha técnica do corpus — Sabesp (datasheet)

Versão de referência para a dissertação (inspirada em Gebru et al., 2021; Bender & Friedman, 2018).

## Motivação

Estudo de sentimento financeiro **orientado à entidade** Sabesp (SBSP3) para o ITI, com avaliação humana de **120** notícias (**360 julgamentos planejados**, três avaliadores por item — não equivalem a julgamentos já concluídos).

## Composição

| Camada | Artefato | Registros (dez/2026) |
|--------|-----------|----------------------|
| Acervo inicial (strict) | `data/water_utilities_corpus/articles_strict_sabesp.csv` | 1.254 |
| Aprovados por qualidade | `python -m modules.datasets layer-funnel` | 1.111 |
| Aprovados também por pertinência (triagem histórica) | idem | 502 |
| Consolidação histórica pós-deduplicação (v1) | documentado na promoção v2 | 501 |
| Incorporações incrementais (campanha de recoleta) | build `20261202_final_exec` | 75 |
| **Corpus oficial congelado v2** (release ativa) | `data/campaigns/sabesp_mestrado/datasets/releases/corpus_official_v2.csv` | **576** |
| Manifesto freeze v2 | `corpus_official_manifest_v2.json` | `status: frozen`, `n_official: 576` |
| População de anotação (atual) | `population_manifest_20261202.json` | **475** |
| Amostra de anotação | `sampling_manifest_OFFICIAL_20261202_DEFINITIVE.json` | **120** |

**Referência histórica (v1, substituída pela v2 como release ativa):**

| Camada | Artefato | Registros |
|--------|-----------|-----------|
| Corpus oficial congelado v1 | `corpus_official_v1.csv` | 502 (entity eligible; sem dedupe de conteúdo na narrativa v1) |
| População de anotação v1 | manifestos anteriores | 401 |

A decomposição documentada do v2 é `502 − 1 dedupe + 75 incrementais = 576` (equivalente a `501 + 75`).

## Integridade (hashes)

| Objeto | SHA-256 | Escopo |
|--------|---------|--------|
| `articles_strict_sabesp.csv` | `57c39f0f0e6b7b014abbb7ea6aa6518b6c72b5f85b2c0bf44add78f6956c1f96` | Acervo strict histórico (registro DR-037 / manifesto v1) |
| `corpus_official_v2.csv` | `1ecc6d7f05f62f2eae9de9bde966dd1f7221f74a287d54d03f41b1758faf57d0` | Release oficial v2 congelada (`artifact_csv_sha256` no manifesto v2) |

Não confundir o hash do strict com o do corpus oficial v2: referem arquivos e versões distintas.

## Coleta e processamento

Coleta histórica por scrapers por veículo; merge strict Sabesp; heurísticas offline de qualidade e elegibilidade (sem modelo).

## Campanha de validação do scraper (promoção v2)

| Métrica | Valor (dez/2026) |
|---------|------------------|
| Matriz | 120/120 células `sabesp_validation_20261201` (encerrada) |
| Recoleta bruta (CSVs) | 1.488 linhas (= soma de tentativas; ver `07_campaigns_and_datasets.md`) |
| Build consolidado `20261202_final_exec` | 576 documentos; 75 linhagem incremental |
| Aceitação | `python -m modules.datasets accept-candidate-build --build-id 20261202_final_exec` |

O candidato promovido constitui o **corpus oficial v2** (`corpus_official_v2_20261202`). A população de anotação e o sorteio de 120 itens foram recalibrados para **475** e manifesto DEFINITIVE de 2026-12-02. Campanha de rotulação liberada com `g1_closed: false` (registro de apoio `CAMPANHA_LIBERADA_20261202.json`).

### Estratos vazios no sorteio (correção documental)

A população elegível tem **32** estratos trimestre×fonte; o sorteio DEFINITIVE alocou itens em **29** estratos com documentos sorteados. Três estratos tinham população N>0 mas **zero** itens na amostra de 120 (limitação do alocador proporcional em estratos pequenos — o sorteio **não** foi refeito):

| Estrato | N população | N amostra |
|---------|-------------|-----------|
| 2022-Q3 \| InfoMoney | 2 | 0 |
| 2024-Q1 \| Money Times | 2 | 0 |
| 2024-Q1 \| Valor Econômico | 1 | 0 |

Expansão de corpus candidata: campanha `sabesp_expansao_2026` (ver `07_campaigns_and_datasets.md` e `collection_protocol_sabesp_expansion.md`).

## Limitações conhecidas

- Exame: predominância de corpo igual ao título (quarentena analítica); matriz adicionou 1 registro; recuperação dirigida utilizável = 0.
- Nov/dez 2022 na recoleta: 140 URLs brutas, 61 utilizáveis pelos critérios atuais.
- Textos integrais: preservação para pesquisa; redistribuição pública sujeita a direitos autorais (Lei 9.610/98).

## Uso pretendido

Classificação, alinhamento humano×modelo, ITI temporal. Não usar para inferência de mercado fora do escopo documentado.

## Manutenção

Bump de `QUALITY_RULES_VERSION` / `ELIGIBILITY_RULES_VERSION` em `modules/datasets/corpus_schema.py`; novo `population_manifest` antes de qualquer re-sorteio.