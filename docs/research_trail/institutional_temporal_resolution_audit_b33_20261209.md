# Auditoria resolução temporal institucional — B.33

## Correção B.33

- `index_date` removido de `PUBLICATION_INDEX_DATE_KINDS`; passa a `NON_PUBLICATION_DATE_KINDS`.
- `transports_publication_day()` e `search_hit_from_complementary_entry` **não** preenchem `hit.published` para `index_date`.
- `resolve_institutional_publication` mantém referência de janela sem `publication_iso` para hipóteses de índice.

## Regressões

- `tests/test_complementary_institutional_temporal_transport.py`: `test_index_date_hypothesis_not_admitted_as_publication`.
- Inventário: `recollection_inventory_b33_20261209`.

## Efeito esperado

- Manifestos MPSP B.32 com `index_date` deixam de admitir data de publicação fictícia no complementar.
- Recuperação Arsesp B.33: URLs com `publication_date` comprovada no índice oficial podem elegibilizar; `index_date` isolado tende a `date_unresolved` até confirmação no documento.

## Evidência de execução

Ver sumário `wave_complementary_arsesp_b33_20261209/complementary_recovery_summary.json` e log `/tmp/fsl-b33-arsesp-recovery.log`.