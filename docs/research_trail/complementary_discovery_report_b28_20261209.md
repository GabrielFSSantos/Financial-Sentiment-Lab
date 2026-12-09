# Descoberta complementar — B.28 (2026-12-09)

Modalidades: `complementary_discovery` (manifesto v1) vs `native_discovery` / `directed_recovery`.

## Agência Brasil

- Manifesto: `configs/campaigns/sabesp_expansao_2026/datasets/complementary_discovery_agencia_brasil_b28_20261209.json`
- Recuperação na origem: **bloqueada** antes do fetch (`manifesto desatualizado: strict_corpus_sha256`).
- Causa: hash de `data/water_utilities_corpus/articles_strict_sabesp.csv` diverge do `scientific_protection_manifest.json` / atestação (`emit_protection_freshness_attestation.py` exit 3).
- Condição de retomada: reemitir atestação com hashes alinhados **sem** `--skip-freshness`.
- URLs descobertas (índice público documentado): 2 (2025-07 economia, 2026-03 justiça).

## CETESB

- Manifesto: `configs/campaigns/sabesp_expansao_2026/datasets/complementary_discovery_cetesb_b28_20261209.json`
- Run: `wave_complementary_cetesb_b28_20261209_v2` (`run_purpose=complementary_discovery`).
- Rota nova: blog editorial HTML (distinto de repositório DAM da B.27).
- Resultado: 0 elegíveis — HTML estático da página não expõe corpo editorial (conteúdo provavelmente renderizado no cliente; amostra com `body_len` ~369 de navegação).
- Próximo passo objetivo: fetch Playwright na mesma URL ou PDF DAM com janela alinhada.

## MPSP

- Pesquisa complementar documentada na onda; recuperação institucional não executada nesta sessão (fila Valor/AP + conflito Playwright).