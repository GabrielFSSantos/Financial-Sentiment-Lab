# Diagnóstico Exame (P2)

## URL sentinela (insight)

- `https://exame.com/insight/exclusivo-oferta-de-sabesp-deve-ter-fatia-primaria-de-r-5-bi-a-r-6-bi/`
- HTTP **404** no HTML público anônimo (título redireciona para paywall Exame IN).
- Classificação: **acesso restrito / rota editorial distinta**, não ausência de pertinência.

## Rota operacional adotada

1. Descoberta via `wp-json/wp/v2/posts?search=…` (mesmas queries da campanha).
2. Extração: HTML do `link` canônico; se corpo ausente ou bloqueado → `ExameScraper` repete via `posts?slug=`.
3. Benchmark editorial separado permanece em `sabesp_scraper_validation`.

## Próximo passo (P4)

- Playwright pontual para rotas `/insight/` com classificação explícita de paywall.
- Não misturar corpo IN com núcleo aberto sem flag de acesso.