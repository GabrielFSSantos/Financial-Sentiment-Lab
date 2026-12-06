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

Bibliografia de princípios (sem limiares): Gebru et al. 2021; Bender & Friedman 2018; Barbaresi 2021 — ver plano §18 e DR-038.