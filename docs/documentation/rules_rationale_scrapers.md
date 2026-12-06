# Rationale das regras de scraper (expansão)

Registro engenharia-local — metas do plano P5/P6, não prescrição bibliográfica.

| Regra | Problema que endereça | Evidência / teste | Limite |
|-------|----------------------|-------------------|--------|
| `min_article_chars=40` | Card/título sem corpo | `test_scraper_url_outcomes.py`, casos title-only | Comunicados curtos Sabesp usam 20 no adaptador institucional |
| Outcomes por URL | Perda de causa de rejeição | `SiteScraper._fetch_article` + `url_attempts/*.jsonl` | Não cobre descoberta sem fetch ainda |
| `partial_limit_reached` | Default 5 páginas busca | `coverage_status` + `last_run_meta` | Não prova censo do portal |
| Greve sem cifra financeira | Viés financeiro em elegibilidade | `test_scraper_url_outcomes::test_greve_operacional` | Só camada anotação; coleta strict usa entidades YAML |
| Views documentais | Misturar opinião/institucional | `test_document_views.py` | Heurística por URL/fonte; gênero fino na P2 |

## Concorrência e locks de matriz

| Problema | Princípio | Decisão local | Evidência |
|----------|-----------|---------------|-----------|
| PID local confundido com lock remoto | Proveniência do processo antes de recuperação | `host` + `lock_token` em `.run.lock`; não remover lock de outro host | `tests/test_matrix_run.py`, `locks_pilot_integrity_20261207.json` |
| Tentativa sem lock grava `matrix_summary` | Não alterar artefatos de run alheia | `acquire_run_lock` antes do `try`; bloqueio em `lock_blocked.jsonl` | `collect_matrix.py` |

## Descoberta institucional

| Problema | Princípio | Decisão local | Evidência |
|----------|-----------|---------------|-----------|
| `page=N` genérico em buscas | Estratégia por portal documentada | `route_listing`, `playwright_page_param`, `query_pages` no relatório | CETESB piloto 20261206 = etapa A; Arsesp `route_listing` com hits |
| `lastmod` exclui URL sem data de publicação | Data de publicação ≠ data de atualização do sitemap | Filtro temporal no sitemap só com data embutida na URL | `test_sitemap_lastmod_filter.py` |
| Ano só no nome do PDF | Não inventar dia/mês de publicação | Precisão `year`/`month` → quarentena temporal; núcleo só com `day` comprovado | `test_institutional_temporal.py`, `arsesp_document_validation_20261208.json` |
| HTML/PDF sem extensão | Identificar recurso antes de `seen_urls` | Sniff PDF por bytes antes do extrator HTML | `institutional_public.py` |

## Sucesso operacional vs cobertura

| Problema | Princípio | Decisão local | Evidência |
|----------|-----------|---------------|-----------|
| Exit 0 com zero documentos | Ausência de evidência ≠ aprovação | `operational` em `matrix_summary` distingue células executadas, descoberta incompleta e aceitas | CETESB `coverage_status: discovery_incomplete` |

## Inventário e benchmark (expansão 2026)

| Problema | Princípio | Decisão local | Evidência |
|----------|-----------|---------------|-----------|
| `complete_csv` por comprimento | Completude editorial ≠ tamanho do campo | Dimensões separadas: `structural_extraction`, `editorial_completeness`, `pertinence_state`, `exposure` | `benchmark_inventory_individual_v2`, `tests/test_benchmark_inventory.py` |
| Inventário só de CSV | Proveniência incompleta | Manifesto `inventory_sources.yaml`; sidecars/meta por run; ligação CVM↔`cvm_pdf_revalidation` | `benchmark_inventory_individual_20261209.json` |
| Espelho CVM–RI | Um evento informacional ≠ N canais | `family_id` + relação `document_mirror_text_exact`; datas por canal preservadas | `cvm_ri_document_families_20261209.json` |
| 53 Exame como aceitação | Independência experimental exige evidência | `exposure: retrospective_validation`; manifesto v2; registro complementar de exposição | `benchmark_exposure_expansion_20261209.json` |
| 151/152 auto_pass Exame | Heurística URL+corpo não é gold editorial | Triagem com `high_risk_assisted_review`; pacote humano separado | `exame_editorial_audit_20261209.json`, `human_review_package_20261209.json` |

## Identidade CVM (IPE)

| Problema | Princípio | Decisão local | Evidência |
|----------|-----------|---------------|-----------|
| Ligação data+comprimento | Identidade ≠ proximidade textual | `record_id = cvm_ipe_{sha256(stable_id)[:12]}` | `cvm_identity.py`, 37/37 em `cvm_revalidated_collection_20261210.json` |
| RAD vs protocolo IPE | Canais distintos, mesma evidência documental | `rad_protocol_hint_unconfirmed` só como pista; vínculo oficial por stable_id | testes `test_cvm_identity_linking.py` |
| Cache CKAN/ZIP | Replay ≠ nova coleta | `catalog_fetch_mode`: `replay` exige manifesto; `refresh` consulta CKAN | `cvm_ipe_catalog.py` |

## Aceitação independente e métricas

| Problema | Princípio | Decisão local | Evidência |
|----------|-----------|---------------|-----------|
| 53 Exame retrospectivos | Independência exige evidência, não run diferente | Mantidos em `retrospective_validation` | `benchmark_exposure_expansion_20261209.json` |
| Partição temporal CVM | Desenvolvimento Q1 piloto vs aceitação Q2 provisória | `benchmark_independent_freeze_cvm_20261210.json` (30 docs) | `freeze_independent_acceptance.py` |
| F1 token-set | Baseline assistido, não gold | `token_set_prf` (+ `token_multiset_prf` para repetição/perda) | `journalistic_editorial_assisted_20261211_protected.json` |
| Manifesto dev sem exclusões | Vazamento amostra/holdout → ajuste de scraper | `scientific_protection_manifest.json` fail-closed; harness gera hashes; L2 sem IDs protegidos | `benchmark_protection.py`, incidente harness 20261210 |
| Gate `frozen_any` | Congelado ≠ aprovado cientificamente | Estados explícitos; métricas+independência obrigatórios | `manifest_gates.py`, `validate_benchmark_manifest --scientific-only` |
| CSV dirigido mistura rejeitados | Denominador inflado | Só `miss=="ok"` no núcleo; ledger `directed_attempts.jsonl` | `run_journalistic_directed_benchmark.py` |
| Stubs Exame no strict | F1=0 não prova falha de extração live | `not_evaluable` se referência &lt;120 chars | relatório assistido protegido 20261211 |
| P8 só planejamento | Candidata deve existir em disco | `materialize_expansion_p8.py` → `dataset.jsonl` + gate | `p8_provisional_materialization_manifest_20261211.json` |
| Export intersecta manifesto | Regeneração reintroduz protegidos | Universo integral (oficial+holdout+classes); validação independente harness | `scientific_protection_v2`, 319 IDs dev |
| InfoMoney liveblog | Página agregada ≠ artigo único | Rejeição `min_chars`/corpo; política: quarentena até timestamps por entrada | ledger dirigido protegido |

Limiares de caracteres (40/120) são **engenharia de triagem**, não achados da literatura.

Bibliografia de princípios (sem limiares): Gebru et al. 2021; Bender & Friedman 2018; Barbaresi 2021 — ver plano §18 e DR-038.