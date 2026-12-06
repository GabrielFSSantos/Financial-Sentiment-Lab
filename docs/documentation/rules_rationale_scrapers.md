# Rationale das regras de scraper (expansão)

Registro engenharia-local — metas do plano P5/P6, não prescrição bibliográfica.

| Regra | Problema que endereça | Evidência / teste | Limite |
|-------|----------------------|-------------------|--------|
| `min_article_chars=40` | Card/título sem corpo | `test_scraper_url_outcomes.py`, casos title-only | Comunicados curtos Sabesp usam 20 no adaptador institucional |
| Outcomes por URL | Perda de causa de rejeição | `SiteScraper._fetch_article` + `url_attempts/*.jsonl` | Não cobre descoberta sem fetch ainda |
| `partial_limit_reached` | Default 5 páginas busca | `coverage_status` + `last_run_meta` | Não prova censo do portal |
| Greve sem cifra financeira | Viés financeiro em elegibilidade | `test_scraper_url_outcomes::test_greve_operacional` | Só camada anotação; coleta strict usa entidades YAML |
| Views documentais | Misturar opinião/institucional | `test_document_views.py` | Heurística por URL/fonte; gênero fino na P2 |

Bibliografia de princípios (sem limiares): Gebru et al. 2021; Bender & Friedman 2018; Barbaresi 2021 — ver plano §18 e DR-038.