# Protocolo de coleta — expansão Sabesp (candidata)

Versão: `sabesp_expansion_protocol_v1` (DR-038). Não altera corpus oficial v2 nem amostra 120×3.

## Escopo empírico

- Entidade-alvo: Sabesp / SBSP3 (`configs/entities.yaml`).
- Janela planejada: 2022-05-02 a 2026-12-31 (inclusive, calendário São Paulo). Até o fechamento do ano, dezembro permanece parcial.
- Views documentais: `modules/datasets/document_views.py` (`journalistic_core`, institucional, opinião, quarentena).

## Pergunta de pertinência (elegibilidade textual)

O documento contém evidência substantiva sobre situação, atividade, decisão, obrigação, risco ou consequência diretamente ligada à Sabesp? Polaridade e retorno de mercado não entram nesta etapa.

## Estados de acesso e extração

Mapeados em `modules/scrapers/schema/outcomes.py`. Falha de rede ou bloqueio não equivale a “irrelevante”. HTTP 200 com shell/card/título-only não conta como corpo integral.

## Cobertura da matriz

Estados em `modules/scrapers/campaign/coverage_status.py`. Teto de artigos ou páginas de busca implica `partial_limit_reached`, nunca “completo” silencioso.

## Fontes habilitadas (P2 — inspeção live)

| Fonte | Descoberta | Observação |
|-------|------------|------------|
| Agência Brasil | `listing_crawl` | Capa de editorias; sem arquivo paginado ainda |
| Mídia NINJA | RSS de busca | `/search/sabesp/feed/rss2/` |
| Agência Pública | WP REST `search` | Preferir API ao `?s=` HTML |
| Exame | WP REST + `ExameScraper` | Fallback JSON por slug; `/insight/` = paywall |
| Sabesp notícias | `playwright_listing` + fetch PW | Data no slug; WAF em HTTP simples |

Piloto jul/2024: `configs/campaigns/sabesp_expansao_2026/pilot_matrix_july2024.yaml` — evidência em `docs/research_trail/expansion_p4_pilot_july2024.json`.

Piloto 6 meses (jan–jun/2024): `pilot_matrix_6months.yaml`, run `pilot_6m_2024h1` — **103** documentos (Exame 99, AP/NINJA 2+2, AB 0). Meses esparsos: `pilot_matrix_spread.yaml` via `scripts/run_expansion_pilot_months.py`. Consolidado em `docs/research_trail/expansion_pilot_6m.json`.

Agência Brasil: paginação `listing_max_pages` + `listing_page_param: pagina` (arquivo histórico ainda pendente).

Fichas: `configs/campaigns/sabesp_expansao_2026/adapters/`.

## Campanha e comandos

```bash
# Matriz mensal (células desabilitadas registram not_executed)
./venv/bin/python -m modules.scrapers.cli.collect_matrix \
  --config configs/campaigns/sabesp_expansao_2026/campaign.yaml \
  --run-id expansao_pilot_YYYYMMDD \
  --dry-run

# Retomar mesma run-id após correção (lock + attempts.jsonl)
```

## Limiares inventariados (não são verdades científicas)

| Regra | Valor | Onde |
|-------|-------|------|
| `min_article_chars` | 40 (20 em comunicados Sabesp) | `configs/scrapers_expansion.yaml` |
| `playwright_max_pages` | 5–30 por fonte | idem |
| `api_max_pages` | 20 | idem |
| `max_articles_per_site` | 5000 | defaults |

Rationale detalhado: `docs/documentation/rules_rationale_scrapers.md`.