# Auditoria — resolução temporal institucional (B.32)

## Defeito B.31

`run_complementary_campaign_recovery` construía `SearchHit(url=…, title="", published="")`, descartando evidências do manifesto.

## Correção B.32

- `ComplementaryIndexEvidence` + `search_hit_from_complementary_entry`.
- `resolve_institutional_publication` consome `index_evidence` com distinção de `date_kind` (publicação vs assinatura/emissão).
- `institutional_public` registra outcomes `date_unresolved` / `date_out_of_scope` em HTML e PDF.
- Regressões: `tests/test_complementary_institutional_temporal_transport.py` (10 cenários do spec).

## Limitação remanescente

Falhas `operational` em MPSP Liferay persistem após transporte temporal — bloqueio de fetch, não de data.