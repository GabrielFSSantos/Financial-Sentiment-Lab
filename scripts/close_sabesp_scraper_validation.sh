#!/usr/bin/env bash
# Fechamento reproduzível após término da matriz sabesp_validation_20261201.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
PY="${ROOT}/venv/bin/python"
CAMPAIGN="${CAMPAIGN:-sabesp_scraper_validation}"
RUN_ID="${RUN_ID:-sabesp_validation_20261201}"

echo "== verify-official-corpus =="
"$PY" -m modules.datasets verify-official-corpus

echo "== benchmark editorial =="
"$PY" scripts/benchmark_five_portals.py

echo "== build candidato (final) =="
"$PY" -m modules.datasets build-candidate-corpus \
  --campaign "$CAMPAIGN" \
  --run-id "$RUN_ID" \
  --phase final

echo "== verify-official-corpus (pós-build) =="
"$PY" -m modules.datasets verify-official-corpus

echo "Fechamento concluído."