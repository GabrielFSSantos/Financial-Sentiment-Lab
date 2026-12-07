# Revisão humana — Onda B.5

## Instrumento vigente

- **HTML:** `outputs/human_review/instrument_20261207_b5/index.html`
- **Manifesto:** `docs/research_trail/human_review_instrument_manifest_20261207_b5.json`
- **Preservado (histórico):** `outputs/human_review/instrument_20261206_b3/`

```bash
xdg-open ~/GitHub/Financial-Sentiment-Lab/outputs/human_review/instrument_20261207_b5/index.html
```

## Estado

| Indicador | B.3/B.4 | B.5 |
|---|--:|--:|
| Prontas (vínculo exato) | 201 | **206** |
| Bloqueadas | 7 | **2** (`missing_capture` — PDFs parciais) |

Famílias CVM–RI (5) desbloqueadas via hash único/sidecar.

## Lotes

1. **lote_1_prioridade** — iniciar aqui (integridade + pertinência).
2. **lote_2_exame_baixo_risco**
3. **lote_3_cvm_ri_familias** — agora com vínculo exato quando aplicável.
4. **lote_4_cvm_pdf_parcial** — avaliar captura **parcial** sem promover a integral.
5. **lote_5_cvm_reserva_aceitacao** — reserva independente; não usar em dev.

Exportar/importar JSON conforme `protocol_version` no manifesto.