# Auditoria — divergência `strict_corpus_sha256` (B.29)

Data: 2026-12-09 (BRT). Classificação: **A (representação física)**.

## Diagnóstico

| Fonte | Hash manifesto (antes) | Hash local (bytes) | Diagnóstico | Disposição |
|---|---|---|---|---|
| `articles_strict_sabesp.csv` | `57c39f0f…6c1f96` | `c38da4d5…9a2cd4` | Serialização/commit `23267bd` (SDumont); 1254 IDs distintos inalterados | Reexportar manifesto via `export_benchmark_protection_manifest.py` |
| Amostragem oficial (harness) | — | — | OK | Sem alteração |
| Exposure registry (harness) | — | — | OK | Sem alteração |
| Holdout CSV (L2) | — | — | OK | Sem alteração |

Comparação de conjuntos de exclusão (exportador draft vs manifesto publicado):

- Record ID hashes: 319 / 319 (Δ = 0)
- URL hashes: 301 / 301 (Δ = 0)
- Texto hashes: 301 / 301 (Δ = 0)

`validate_protection_invariants.py`: **ok**.  
`emit_protection_freshness_attestation.py`: **exit 0** (atestação renovada, sem `--skip-freshness`).

## Manifesto publicado (pós-B.29)

- `scientific_protection_manifest.json` content SHA: `83f8460f25103030f872717292a3d75a156006fb01d03409afa4f6634deb5c0a`
- `strict_corpus_sha256` declarado: `c38da4d58bbf0172698ee6a9cbfe0a4cdb51e3929c6c4cefa54d7512869a2cd4`

Não foram expostos IDs de documentos protegidos nem conteúdo textual.