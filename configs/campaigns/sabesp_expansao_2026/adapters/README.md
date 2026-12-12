# Fichas técnicas P2 — adaptadores habilitados

Inspeção ao vivo em 2026-12-06. Estados: `enabled` | `limited` | `pending`.

| Fonte | Descoberta | Extração | Limitação |
|-------|------------|----------|-----------|
| agencia_brasil | `listing_crawl` em editorias + **paginação** `?pagina=N` (até 8 págs/editoria) | `.region-content p` | Arquivo histórico ainda limitado; `?s=` inoperante |
| sabesp_noticias | **`sabesp_cms_api`** (desde 2026-12-11): API pública do CMS (`/news`, `/notices`) com `startDate/endDate` e `page/perPage`; detalhe `/{canal}/{id}` com corpo HTML em base64. Antes: `playwright_listing` | `main .content p, main .content li` (HTML decodificado) | `?page=N` da página HTML é ignorado (bytes idênticos à página 1), daí a capa recente só na rota antiga; `notices` sem itens antes de 2024; `releases` vazio |
| midia_ninja | RSS `search/sabesp/feed/rss2/` | WP theme `article p` | Feed mistura textos sem Sabesp — filtro RSS + entidade strict |
| agencia_publica | WP REST `search=sabesp` | `.entry-content p` | Playwright `?s=` não filtra |
| exame | WP REST (herdado) | HTML + **fallback** `wp-json` por slug | Rotas `/insight/` retornam 404 no HTML; sentinela inacessível sem assinatura |

Detalhes Exame: `exame_diagnostico.md`.