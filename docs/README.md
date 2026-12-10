# Documentação — Financial Sentiment Lab

Entrada na raiz: [README.md](../README.md).

## Pilares

| Pasta | Papel |
| --- | --- |
| [research_trail/](research_trail/README.md) | Pesquisa — fases F0–F6, decisões, Parte 4 = números oficiais |
| [documentation/](documentation/README.md) | Código — módulos, ITI, regras, testes |
| [references/](references/) | BibTeX, PDFs, notas por obra |
| [dissertacao_ppgcc/](dissertacao_ppgcc/) | Manuscrito LaTeX (`output/dissertacao_ppgcc.pdf`, abnTeX2) |

Slides de qualificação: Google Apresentações (deck operacional fora deste repositório). Dissertação: [`dissertacao_ppgcc/README.md`](dissertacao_ppgcc/README.md).

## Por onde começar

| Leitor | Rota |
| --- | --- |
| Desenvolvedor | [13_dev_reading_guide](documentation/13_dev_reading_guide.md) → [11_end_to_end_flow](documentation/11_end_to_end_flow.md) |
| Pesquisador / banca | [research_trail](research_trail/README.md) · dissertação |
| Corpus candidato Sabesp (sem promoção) | [research_trail/README.md § expansão](research_trail/README.md#corpus-candidato-sabesp-expansão-sem-promoção) — pacote B.48 |
| Cluster SDumont | [07_santos_dumont](documentation/07_santos_dumont.md) |

Prosa em PT-BR; paths e código em inglês — [CONTRIBUTING.md](../CONTRIBUTING.md).

## Manutenção

| Mudança | Onde |
| --- | --- |
| Fase F*, decisão metodológica | [decision-register](research_trail/decision-register.md) + [part-03](research_trail/part-03-phases.md) |
| Regra de negócio | [12_business_rules](documentation/12_business_rules.md) |
| Módulo / config | [documentation/](documentation/README.md) |
| Anotação manual | [14_manual_annotation](documentation/14_manual_annotation.md) |
| Campanha ITI (configs `iti_v2/`) | [part-04 §4.7](research_trail/part-04-results.md) · `./scripts/campaigns/iti_v2.sh` · aceite `logs/iti_v2/acceptance_latest.md` |

Artefatos numéricos e logs de cluster: `outputs/` (gitignored). Export LaTeX da dissertação: passo opcional de `iti_v2.sh postprocess` com `FSL_LATEX_EXPORT_ROOT` no ambiente local (ver [13_dev_reading_guide.md](documentation/13_dev_reading_guide.md)).
