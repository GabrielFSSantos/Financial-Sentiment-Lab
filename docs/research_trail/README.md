# Trajetória experimental — Financial Sentiment Lab

Narrativa metodológica (Trilha A, Sabesp). Números oficiais na **Parte 4**; fórmulas em [documentation](../documentation/README.md); bibliografia em [references](../references/). Direcionamento original: [Apêndice C](appendices.md#apêndice-c--direcionamento-da-pesquisa-2008).

## Partes

| Parte | Arquivo |
| --- | --- |
| 0 — Enquadramento | [part-00-framing.md](part-00-framing.md) |
| 1 — ITI | [part-01-iti.md](part-01-iti.md) |
| 2 — Protocolo | [part-02-protocol.md](part-02-protocol.md) |
| 3 — Fases F0–F6 | [part-03-phases.md](part-03-phases.md) |
| 4 — **Resultados oficiais** | [part-04-results.md](part-04-results.md) |
| 5 — Lacunas | [part-05-gaps.md](part-05-gaps.md) |
| 6 — Próximo ciclo | [part-06-next-cycle.md](part-06-next-cycle.md) |
| Apêndices | [appendices.md](appendices.md) |
| Decisões (ADR-lite) | [decision-register.md](decision-register.md) |
| Citação em prosa | [citation-conventions.md](citation-conventions.md) |

| Público | Rota |
| --- | --- |
| Banca / orientador | Partes 0–2, 4 + [Dissertacao](../dissertacao_ppgcc/) |
| Dev / reprodução | Parte 4 + [11_end_to_end_flow](../documentation/11_end_to_end_flow.md) |

## Corpus candidato Sabesp (expansão, sem promoção)

Pacote candidato **materializado** mais recente: onda **B.58** (`candidate_delivery_package_b58_20261212_121816.json` / matriz `global_coverage_matrix_b58_recoleta_20261212_121816.json` / inventário individual `benchmark_inventory_individual_b58_20261212_121816.json`). Plano `exec.md` sha256 `6391bbfe9c84fb1c8e6dbbe4c5149962f8a0ab913b9c890300657d388c52c777`. Runner operacional: `modules/datasets/scripts/run_scientific_wave_b54.py` com `--wave B58` e modos `--only-backlog` / `--only-consolidate`. Manifesto de coleta: `configs/campaigns/sabesp_expansao_2026/collection_execution_manifest_b50_20261210.json`. Predecessor documental do pacote B.58: B.57 `20261211_153859`. P6 dev reconciliado **2156** (aceitação candidata **83**, incl. painel CVM congelado 30 + Exame 53); rota Sabesp Notícias `sabesp_cms_api` e atestação `config_compat_attestations.json`. Pacote B.57 permanece em `candidate_delivery_package_b57_20261211_153859.json`. Baseline ledger B.43 preservado — sem promoção automática (`G4`–`G6` NO_GO); backlog acionável e supervisor: relatório coordenador B.58 na harness.
