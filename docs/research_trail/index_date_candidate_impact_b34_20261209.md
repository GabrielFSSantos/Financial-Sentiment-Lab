# Impacto `index_date` pré-B.33 — visão sucessora (B.34)

Data: 2026-12-09 (BRT). Baseline inventário: `20261209_174653`.

## Regra B.33 preservada

`index_date` ∉ transporte de `hit.published` (`complementary_evidence.PUBLICATION_INDEX_DATE_KINDS`).

## Verificação inventário B.33

Varredura dos 5 candidatos **Arsesp** e 4 **Agência Brasil**: nenhum candidato consolidado admite `publication_iso` exclusivamente por `index_date` na visão atual.

Candidatos Arsesp provenientes de 2022-Q3 permanecem válidos (ldl1282–1285, ldl1278) — fora do escopo de rebaixamento B.34.

## Manifesto B.33 Arsesp

`complementary_discovery_arsesp_b33.json` agora **falha** `validate_complementary_manifest_for_execution` (janela out/2023 vs evidências 2022/2024 e data estimada). Evita repetição operacional do erro de planejamento.

## Ação sucessora

Manifestos B.34 por janela (`complementary_discovery_arsesp_*_b34.json`, `complementary_discovery_agencia_brasil_*_b34.json`) com validação pré-execução integrada ao `run_complementary_campaign_recovery`.