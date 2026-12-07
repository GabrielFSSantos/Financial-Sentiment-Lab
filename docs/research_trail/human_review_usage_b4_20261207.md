# Revisão humana — instruções de uso (Onda B.4)

## Instrumento vigente

- HTML: `outputs/human_review/instrument_20261206_b3/index.html`
- Manifesto: `docs/research_trail/human_review_instrument_manifest_20261206_b3.json`

## Abrir (Linux com interface gráfica)

```bash
xdg-open ~/GitHub/Financial-Sentiment-Lab/outputs/human_review/instrument_20261206_b3/index.html
```

Não testado nesta rodada em ambiente sem display; use o caminho absoluto acima no navegador local.

## Ordem recomendada dos lotes

| Lote | Tarefas | Finalidade |
|------|--------:|------------|
| **lote_1_prioridade** | 57 | Integridade editorial e pertinência — URLs com vínculo exato |
| **lote_2_exame_baixo_risco** | 114 | Exame e demais jornalísticos de menor risco editorial |
| **lote_3_cvm_ri_familias** | 5 | Famílias CVM–RI (bloqueadas até membro localizado) |
| **lote_4_cvm_pdf_parcial** | 2 | Capturas PDF parciais — não promover a integral |
| **lote_5_cvm_reserva_aceitacao** | 30 | Reserva para aceitação independente — não usar em dev |

**Inicie por `lote_1_prioridade`.** Os lotes 3 e 4 permanecem bloqueados (7 tarefas) até evidência documental; a recuperação por sidecars CVM na B.4 deve permitir re-gerar o instrumento para desbloquear famílias quando o pesquisador autorizar nova exportação.

## Avaliação

1. **Integridade** — corpo principal completo, sem agregador, stub ou título repetido como corpo.
2. **Pertinência** — Sabesp substantiva no texto (separada de polaridade/sentimento).
3. **Ausência de conteúdo** — registre explicitamente; não invente texto.

## Salvar e exportar

- Rascunho: armazenamento local do navegador (mesmo host/caminho do HTML).
- Exportar JSON com `protocol_version` e `instrument_version` do manifesto.
- Reimportar no mesmo instrumento para restaurar rascunho.

## Importar respostas

Use o fluxo de importação embutido no HTML (botão/documentação no painel). Não sobrescreva exportações anteriores; versione por data no nome do arquivo.