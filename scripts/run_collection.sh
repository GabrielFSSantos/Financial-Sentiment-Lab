#!/usr/bin/env bash
# Coleta documental (campanha/config explícitos; não promove corpus oficial).
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
cd "$ROOT"
PY="${ROOT}/venv/bin/python"
if [[ ! -x "$PY" ]]; then
  echo "venv ausente — rode ./scripts/setup_env.sh" >&2
  exit 1
fi
exec "$PY" -m modules.scrapers.cli.collect_matrix "$@"