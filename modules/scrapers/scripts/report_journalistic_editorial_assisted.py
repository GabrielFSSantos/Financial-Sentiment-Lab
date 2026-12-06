"""Compara coleta dirigida vs referência strict (assistido)."""

from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from modules.datasets.benchmark_protection import exclusion_reason, load_protection_manifest
from modules.scrapers import PROJECT_ROOT
from modules.scrapers.benchmark.editorial_metrics import token_multiset_prf, token_set_prf
from modules.scrapers.scripts.materialize_journalistic_benchmark_urls import _load_rows


def _load_run_csv(run_id: str, name: str) -> dict[str, dict[str, str]]:
    path = (
        PROJECT_ROOT
        / f"data/campaigns/sabesp_expansao_2026/scrapers/runs/{run_id}/raw/{name}"
    )
    out: dict[str, dict[str, str]] = {}
    if not path.is_file():
        return out
    try:
        csv.field_size_limit(min(sys.maxsize, 10_000_000))
    except OverflowError:
        csv.field_size_limit(10_000_000)
    with path.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            url = row.get("url")
            if url:
                out[url] = row
    return out


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-id", default="wave_b_journalistic_directed_20261210")
    parser.add_argument(
        "--protection-manifest",
        default="configs/campaigns/sabesp_expansao_2026/benchmark/scientific_protection_manifest.json",
        type=Path,
    )
    parser.add_argument("--min-reference-chars", type=int, default=120)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()

    protection = load_protection_manifest(PROJECT_ROOT / args.protection_manifest, required=True)
    strict = {
        r.get("url"): r
        for r in _load_rows(PROJECT_ROOT / "data/water_utilities_corpus/articles_strict_sabesp.csv")
    }
    portals = {
        "g1_economia": "g1_economia.csv",
        "infomoney": "infomoney.csv",
        "money_times": "money_times.csv",
        "valor": "valor.csv",
        "exame": "exame.csv",
    }
    by_portal: dict = {}
    for portal, fname in portals.items():
        fetched = _load_run_csv(args.run_id, fname)
        pairs = []
        for url, row in fetched.items():
            ref_row = strict.get(url)
            ref_body = (ref_row or {}).get("noticia") or ""
            hyp_body = row.get("noticia") or ""
            rid = (ref_row or {}).get("id") or row.get("id") or ""
            if rid and exclusion_reason(protection=protection, record_id=str(rid), url=url):
                continue
            if len(ref_body.strip()) < args.min_reference_chars:
                pairs.append(
                    {
                        "url": url,
                        "evaluable": False,
                        "reason": "reference_stub_or_partial_strict",
                        "reference_len": len(ref_body),
                        "hypothesis_len": len(hyp_body),
                    }
                )
                continue
            if not hyp_body.strip():
                pairs.append(
                    {
                        "url": url,
                        "evaluable": False,
                        "reason": "empty_hypothesis",
                        "reference_len": len(ref_body),
                        "hypothesis_len": 0,
                    }
                )
                continue
            scores_set = token_set_prf(ref_body, hyp_body)
            scores_multi = token_multiset_prf(ref_body, hyp_body)
            pairs.append(
                {
                    "url": url,
                    "evaluable": True,
                    "reference_type": "strict_historical_snapshot",
                    "token_set_prf": scores_set.__dict__,
                    "token_multiset_prf": scores_multi.__dict__,
                    "hypothesis_len": len(hyp_body),
                    "reference_len": len(ref_body),
                }
            )
        if pairs:
            f1s = [
                p["token_set_prf"]["f1"]
                for p in pairs
                if p.get("evaluable") and p["token_set_prf"]["f1"] is not None
            ]
            by_portal[portal] = {
                "n_rows": len(fetched),
                "n_evaluable": sum(1 for p in pairs if p.get("evaluable")),
                "n_not_evaluable": sum(1 for p in pairs if not p.get("evaluable")),
                "mean_f1_token_set": round(sum(f1s) / len(f1s), 4) if f1s else None,
                "pairs": pairs,
            }

    payload = {
        "schema_version": "journalistic_editorial_assisted_v1",
        "generated_at": datetime.now(ZoneInfo("America/Sao_Paulo")).isoformat(),
        "run_id": args.run_id,
        "nature": "assisted_reference_strict_snapshot_not_live_page",
        "portals": by_portal,
    }
    args.out.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print(
        json.dumps(
            {k: {"n_evaluable": v.get("n_evaluable"), "n_rows": v.get("n_rows")} for k, v in by_portal.items()},
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())