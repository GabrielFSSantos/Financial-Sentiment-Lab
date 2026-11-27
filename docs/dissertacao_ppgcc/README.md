# Dissertação PPGCC/UFSJ — ITI / saneamento

```bash
cd docs/dissertacao_ppgcc
make pdf
```

**PDF:** única cópia de entrega em `output/dissertacao_ppgcc.pdf`. Artefatos LaTeX ficam em `build/`; `make clean` remove efêmeros.

Volume completo (`\qualificacaoparcialfalse`): espere **~56 páginas**. `make pdf` falha se o `.bbl` não for gerado ou restarem citações indefinidas. Regressão opcional: `make verify` (variável `FSL_BASELINE_PDF` aponta para um PDF de referência).

## Estrutura

| Pasta / arquivo | Função |
|-----------------|--------|
| `dissertacao_ppgcc.tex` | Master do manuscrito |
| `chapters/` | Capítulos e pré-textual (`00_` … `99_`) |
| `styles/` | Classe UFSJ, pacotes abnTeX2, `.bst`, `.sty` |
| `referencias.bib` | Bibliografia |
| `generated/tables/` | Tabelas do capítulo de resultados |
| `generated/figures/results/` | Figuras da campanha empírica |
| `build/` | LaTeX intermediário (não versionar) |
| `output/` | PDF final (não versionar) |

## Stack LaTeX (abnTeX2)

O master usa `\documentclass{ufsj-abntex2}` — classe em `styles/ufsj-abntex2.cls`, derivada do abnTeX2.

`\qualificacaoparcialtrue` no master limita a caps. 1–2 + apêndice; o padrão é o volume completo.

## Regenerar números e figuras

Na raiz do lab:

```bash
./scripts/campaigns/iti_v2.sh postprocess iti_v2_prod_20261022
```

Com `FSL_LATEX_EXPORT_ROOT` apontando para o diretório que contém `scripts/dissertation/iti_v2/`, o pós-processamento atualiza `generated/` e pode chamar `make pdf` nesta pasta.

Números canônicos: `docs/research_trail/part-04-results.md` §4.7.