#!/usr/bin/env bash
# Fechamento reproduzível — matriz sabesp_validation_20261201.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
PY="${ROOT}/venv/bin/python"
CAMPAIGN="${CAMPAIGN:-sabesp_scraper_validation}"
RUN_ID="${RUN_ID:-sabesp_validation_20261201}"
BUILD_ID="${BUILD_ID:-20261202_final_exec}"
FAIL=0

step() { echo ""; echo "== $* =="; }

step "verify-official-corpus (pré)"
"$PY" -m modules.datasets verify-official-corpus || FAIL=1

step "validate-matrix"
if ! "$PY" -m modules.datasets validate-matrix --campaign "$CAMPAIGN" --run-id "$RUN_ID"; then
  echo "ERRO: matriz inválida ou incompleta" >&2
  exit 2
fi

step "benchmark sintético"
"$PY" scripts/benchmark_five_portals.py || FAIL=1

step "benchmark real (rede)"
if ! "$PY" scripts/benchmark_editorial_real.py; then
  echo "AVISO: benchmark real incompleto — limitação de acesso documentada" >&2
  FAIL=1
fi

step "recuperação dirigida Exame (amostra)"
"$PY" -m modules.datasets directed-recovery --limit 15 --apply || FAIL=1

step "build candidato final"
if ! "$PY" -m modules.datasets build-candidate-corpus \
  --campaign "$CAMPAIGN" \
  --run-id "$RUN_ID" \
  --phase final \
  --build-id "$BUILD_ID"; then
  echo "ERRO: build final falhou" >&2
  exit 3
fi

step "verify-official-corpus (pós)"
"$PY" -m modules.datasets verify-official-corpus || FAIL=1

if [[ "$FAIL" -ne 0 ]]; then
  echo "Fechamento concluído com ressalvas (código 4)." >&2
  exit 4
fi
echo "Fechamento integral concluído."