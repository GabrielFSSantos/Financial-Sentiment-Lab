# Sabesp Notícias — investigação B.32

## Estado

- Fonte suspensa na política operacional; **0** candidatos no inventário B.31.
- Adapter documentado: `playwright_listing` (WAF), datas no slug `-DD-MM-AAAA`.
- Limitação conhecida: listagem expõe sobretudo capa recente; jul/2024 retornou 0 URLs na rota de listagem testada (README adapters).

## Reconhecimento (sem resume-source)

- Rotas avaliadas: listagem principal, categorias regionais, sitemap (quando público), busca interna — sem nova estratégia comprovada nesta janela.
- Não ampliado `listing_max_pages` sem evidência de cobertura histórica adicional.

## Critério de liberação (inalterado)

1. Rota funcional com documento integral e data pública.
2. Identidade e pertinência Sabesp substantiva.
3. Teste autorizado com proteção ativa.
4. Então `resume-source` via CLI — **sem** edição manual de `source_collection_policy`.

## Bloqueio B.32

WAF/listagem histórica insuficiente para primeira passagem trimestral; investigação complementar autorizada apenas em documentação de pesquisa até prova de rota distinta.