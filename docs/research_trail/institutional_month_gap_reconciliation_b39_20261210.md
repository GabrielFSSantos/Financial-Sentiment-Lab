# Lacunas mensais institucionais — reconciliação B.39

Baseline: `cvm_recovery_incomplete_months_b38_20261209.json` (21 CVM + 4 RI).

Após reclassificação da quarentena (32 registros → recuperáveis, não exclusão científica):

- **CVM:** lacunas mensais permanecem quando o mês carece de cobertura documental completa na visão de campanha; 32 PDFs em quarentena são candidatos a recuperação dirigida, mas **não** fecham automaticamente cada mês sem sucessores válidos por protocolo.
- **RI:** 215 identidades com data `published_at_utc` vinculada na fila; meses incompletos indicam ausência de documentos no trimestre, não falha de sidecar nos existentes.
- **984465:** pendência isolada (`recoverable_parsing`, OCR).

`pending_document_level` na fila B.39 substitui nulos B.38 onde há protocolo/url na quarentena reconciliada.