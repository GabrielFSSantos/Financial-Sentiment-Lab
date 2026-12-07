#!/usr/bin/env python3
"""Prontidão P6 derivada do acceptance_manifest.yaml (sem métricas inventadas)."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

from modules.scrapers import PROJECT_ROOT

_MANIFEST = PROJECT_ROOT / "configs/campaigns/sabesp_expansao_2026/benchmark/acceptance_manifest.yaml"
_SITES = (
    "g1_economia",
    "infomoney",
    "money_times",
    "valor",
    "exame",
    "agencia_brasil",
    "midia_ninja",
    "agencia_publica",
    "sabesp_noticias",
    "sabesp_ri",
    "arsesp",
    "cetesb",
    "mp_sp",
    "cvm_ipe",
)


def main() -> int:
    raw = yaml.safe_load(_MANIFEST.read_text(encoding="utf-8"))
    dev = raw.get("development_sets") or {}
    acc = raw.get("acceptance_sets") or {}
    rows = []
    for site in _SITES:
        d = dev.get(site) or {}
        a = acc.get(site) or {}
        rows.append(
            {
                "source": site,
                "development_status": d.get("status", "not_documented"),
                "acceptance_status": a.get("status", "not_documented"),
                "acceptance_scientific_state": a.get("scientific_state", a.get("status")),
                "independence_proven": a.get("independence_proven"),
                "human_reference": a.get("status", "frozen_pending_evaluation")
                if "pending" in str(a.get("status", ""))
                else a.get("status", "not_documented"),
                "benchmark_evidence": a.get("reference_artifact") or d.get("evidence"),
                "note": a.get("note") or d.get("note"),
            }
        )
    payload = {
        "schema_version": "p6_readiness_matrix_v2",
        "generated_at": datetime.now(ZoneInfo("America/Sao_Paulo")).isoformat(),
        "source_manifest": _MANIFEST.relative_to(PROJECT_ROOT).as_posix(),
        "metrics_thresholds": raw.get("metrics"),
        "sources": rows,
    }
    out = PROJECT_ROOT / "docs/research_trail/p6_readiness_by_source_b8_20261207.json"
    out.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())