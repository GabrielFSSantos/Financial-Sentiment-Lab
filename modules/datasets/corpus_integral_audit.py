"""Auditoria integral do strict Sabesp (1.254) — estrutural e reconciliação."""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path
from typing import Any

from modules.datasets.corpus_prepare import build_dedup_map
from modules.datasets.corpus_quality import assess_text, read_csv_dicts


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _norm_body(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip().lower())


def summarize_strict(rows: list[dict[str, str]]) -> dict[str, Any]:
    ids = [r.get("id", "") for r in rows]
    summary: dict[str, Any] = {
        "n_rows": len(rows),
        "n_unique_ids": len(set(ids)),
        "n_unique_urls": len({r.get("url", "") for r in rows}),
    }
    title_body_same = 0
    short_body = 0
    long_49k = 0
    long_100k = 0
    by_fonte: Counter[str] = Counter()
    title_only_by_fonte: Counter[str] = Counter()
    dates: list[str] = []
    for r in rows:
        tit = r.get("titulo", "")
        body = r.get("noticia", "")
        fonte = r.get("fonte", "") or "(empty)"
        by_fonte[fonte] += 1
        nb = _norm_body(tit)
        bb = _norm_body(body)
        if nb and nb == bb:
            title_body_same += 1
            title_only_by_fonte[fonte] += 1
        if len(body or "") < 200:
            short_body += 1
        if len(body or "") > 49_000:
            long_49k += 1
        if len(body or "") > 100_000:
            long_100k += 1
        d = (r.get("data") or "")[:10]
        if d:
            dates.append(d)
    summary.update(
        {
            "title_equals_body_n": title_body_same,
            "body_under_200_n": short_body,
            "body_over_49k_n": long_49k,
            "body_over_100k_n": long_100k,
            "by_fonte": dict(by_fonte),
            "title_only_by_fonte": dict(title_only_by_fonte),
            "date_min": min(dates) if dates else "",
            "date_max": max(dates) if dates else "",
            "n_distinct_dates": len(set(dates)),
        }
    )
    months = {(d[:7]) for d in dates if len(d) >= 7}
    summary["months_with_zero_rows_hint"] = [
        m for m in ("2022-11", "2022-12") if m not in months
    ]
    q_ok = sum(
        1
        for r in rows
        if assess_text(r.get("titulo", ""), r.get("noticia", ""), fonte=r.get("fonte", ""), url=r.get("url", "")).evaluable_for_annotation
    )
    summary["quality_evaluable_for_annotation_n"] = q_ok
    return summary


def body_hash_groups(rows: list[dict[str, str]]) -> list[list[str]]:
    by_hash: dict[str, list[str]] = defaultdict(list)
    for r in rows:
        h = _norm_body(r.get("noticia", ""))
        if h:
            by_hash[h].append(r.get("id", ""))
    return [ids for ids in by_hash.values() if len(ids) > 1]


def reconcile_triagem(
    rows: list[dict[str, str]],
    triagem_path: Path,
) -> list[dict[str, str]]:
    import csv

    with triagem_path.open(newline="", encoding="utf-8-sig") as f:
        triagem = list(csv.DictReader(f))
    by_id: dict[str, dict[str, str]] = {}
    for r in triagem:
        nid = r.get("id") or r.get("id_noticia") or ""
        if nid:
            by_id[nid] = r
    divergences: list[dict[str, str]] = []
    for r in rows:
        nid = r.get("id", "")
        ext = by_id.get(nid)
        if not ext:
            divergences.append({"id": nid, "issue": "missing_in_triagem"})
            continue
        q = assess_text(r.get("titulo", ""), r.get("noticia", ""), fonte=r.get("fonte", ""), url=r.get("url", ""))
        expected_pass = q.evaluable_for_annotation
        ext_pass = str(ext.get("passa_regra_qualidade_DR022_reconstruida", "")).lower() == "true"
        if expected_pass != ext_pass:
            divergences.append(
                {
                    "id": nid,
                    "issue": "dr022_pass_mismatch",
                    "code_now": str(expected_pass),
                    "triagem": str(ext_pass),
                }
            )
    return divergences


def run_integral_audit(
    strict_csv: Path,
    *,
    triagem_csv: Path | None = None,
    output_dir: Path,
) -> dict[str, Path]:
    rows = read_csv_dicts(strict_csv)
    output_dir.mkdir(parents=True, exist_ok=True)
    summary = summarize_strict(rows)
    summary["strict_sha256"] = file_sha256(strict_csv)
    dup_groups = body_hash_groups(rows)
    summary["duplicate_body_groups_n"] = len(dup_groups)
    summary["duplicate_body_groups_sample"] = dup_groups[:5]

    import pandas as pd

    _, dedup_map = build_dedup_map(pd.DataFrame(rows))
    dedup_out = output_dir / "duplicate_map_integral.json"
    dedup_out.write_text(
        json.dumps(dedup_map.to_dict(orient="records"), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    cal: dict[str, int] = defaultdict(int)
    for r in rows:
        cal[(r.get("data") or "")[:10]] += 1
    gaps_path = output_dir / "coverage_calendar.json"
    gaps_path.write_text(json.dumps(dict(sorted(cal.items())), ensure_ascii=False, indent=2), encoding="utf-8")

    summary_path = output_dir / "corpus_integral_summary.json"
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    paths: dict[str, Path] = {"summary": summary_path, "dedup_map": dedup_out, "calendar": gaps_path}
    if triagem_csv and triagem_csv.is_file():
        divs = reconcile_triagem(rows, triagem_csv)
        div_path = output_dir / "triagem_reconcile_divergences.csv"
        if divs:
            import csv

            with div_path.open("w", encoding="utf-8", newline="") as f:
                w = csv.DictWriter(f, fieldnames=list(divs[0].keys()))
                w.writeheader()
                w.writerows(divs)
        else:
            div_path.write_text("id,issue\n", encoding="utf-8")
        summary["triagem_divergences_n"] = len(divs)
        paths["triagem_divergences"] = div_path
    return paths