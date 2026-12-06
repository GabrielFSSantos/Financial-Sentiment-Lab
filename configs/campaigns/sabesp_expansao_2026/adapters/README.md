# Fichas técnicas P2 — adaptadores habilitados

Inspeção ao vivo em 2026-12-06. Estados: `enabled` | `limited` | `pending`.

| Fonte | Descoberta | Extração | Limitação |
|-------|------------|----------|-----------|
| agencia_brasil | `listing_crawl` em editorias + **paginação** `?pagina=N` (até 8 págs/editoria) | `.region-content p` | Arquivo histórico ainda limitado; `?s=` inoperante |
| sabesp_noticias | **`playwright_listing`** (WAF); data no slug `-DD-MM-AAAA` | `main .content p` | Capa recente só; jul/2024 = 0 URLs na listagem |
| midia_ninja | RSS `search/sabesp/feed/rss2/` | WP theme `article p` | Feed mistura textos sem Sabesp — filtro RSS + entidade strict |
| agencia_publica | WP REST `search=sabesp` | `.entry-content p` | Playwright `?s=` não filtra |
| exame | WP REST (herdado) | HTML + **fallback** `wp-json` por slug | Rotas `/insight/` retornam 404 no HTML; sentinela inacessível sem assinatura |

Detalhes Exame: `exame_diagnostico.md`.