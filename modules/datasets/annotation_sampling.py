"""Amostragem estratificada para anotação (F2.4) — sem uso de previsões de modelo."""

from __future__ import annotations

import hashlib
import json
import math
import random
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from modules.datasets.annotation_eligibility import assess_annotation_focus, campaign_status
from modules.datasets.corpus_quality import assess_text


def quarter_key(date_str: str) -> str:
    d = (date_str or "")[:10]
    if len(d) < 7 or not d[:4].isdigit():
        return "unknown"
    y, m = int(d[:4]), int(d[5:7])
    return f"{y}-Q{(m - 1) // 3 + 1}"


def stratum_key(fonte: str, date_str: str) -> str:
    f = (fonte or "").strip() or "(empty)"
    return f"{quarter_key(date_str)}|{f}"


def population_sha256(news_ids: list[str]) -> str:
    payload = "\n".join(sorted(news_ids))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def finite_population_sample_size(
    n_pop: int,
    *,
    z: float = 1.96,
    p: float = 0.5,
    e: float = 0.09,
) -> int:
    """Tamanho amostral para proporção, população finita (planejamento)."""
    if n_pop <= 1 or e <= 0:
        return 0
    num = n_pop * (z**2) * p * (1 - p)
    den = (e**2) * (n_pop - 1) + (z**2) * p * (1 - p)
    return max(1, math.ceil(num / den))


def eligible_rows(
    rows: list[dict[str, str]],
    *,
    exclude_ids: frozenset[str] | None = None,
) -> list[dict[str, str]]:
    exclude = exclude_ids or frozenset()
    out: list[dict[str, str]] = []
    for r in rows:
        nid = r.get("id", r.get("news_id", ""))
        if not nid or nid in exclude:
            continue
        q = assess_text(
            r.get("titulo", ""),
            r.get("noticia", ""),
            fonte=r.get("fonte", ""),
            url=r.get("url", ""),
        )
        if not q.evaluable_for_annotation:
            continue
        out.append(r)
    return out


def entity_eligible_rows(
    rows: list[dict[str, str]],
    *,
    exclude_ids: frozenset[str] | None = None,
) -> list[dict[str, str]]:
    """População de sorteio: qualidade textual + foco Sabesp (keep)."""
    exclude = exclude_ids or frozenset()
    out: list[dict[str, str]] = []
    for r in rows:
        nid = r.get("id", r.get("news_id", ""))
        if not nid or nid in exclude:
            continue
        q = assess_text(
            r.get("titulo", ""),
            r.get("noticia", ""),
            fonte=r.get("fonte", ""),
            url=r.get("url", ""),
        )
        if not q.evaluable_for_annotation:
            continue
        v = assess_annotation_focus(
            r.get("titulo", ""),
            r.get("noticia", ""),
            fonte=r.get("fonte", ""),
            url=r.get("url", ""),
        )
        if campaign_status(v) != "keep":
            continue
        out.append(r)
    return out


def allocate_strata(
    by_stratum: dict[str, list[dict[str, str]]],
    n_total: int,
) -> dict[str, int]:
    """Alocação proporcional com maiores restos (Hamilton)."""
    n_pop = sum(len(v) for v in by_stratum.values())
    if n_pop == 0 or n_total <= 0:
        return {}
    alloc: dict[str, float] = {}
    for k, items in by_stratum.items():
        alloc[k] = n_total * len(items) / n_pop
    floors = {k: int(math.floor(v)) for k, v in alloc.items()}
    remain = n_total - sum(floors.values())
    remainders = sorted(
        ((k, alloc[k] - floors[k]) for k in alloc),
        key=lambda x: (-x[1], x[0]),
    )
    for i in range(remain):
        if i < len(remainders):
            floors[remainders[i][0]] += 1
    for k, items in by_stratum.items():
        floors[k] = min(floors.get(k, 0), len(items))
    deficit = n_total - sum(floors.values())
    if deficit > 0:
        for k in sorted(by_stratum, key=lambda x: len(by_stratum[x]), reverse=True):
            room = len(by_stratum[k]) - floors[k]
            add = min(room, deficit)
            floors[k] += add
            deficit -= add
            if deficit <= 0:
                break
    return floors


def stratified_draw(
    rows: list[dict[str, str]],
    *,
    n_total: int,
    seed: int,
    exclude_ids: frozenset[str] | None = None,
    use_entity_eligibility: bool = False,
) -> dict[str, Any]:
    exclude = exclude_ids or frozenset()
    if use_entity_eligibility:
        pool = entity_eligible_rows(rows, exclude_ids=exclude)
    else:
        pool = eligible_rows(rows, exclude_ids=exclude)
    by_stratum: dict[str, list[dict[str, str]]] = defaultdict(list)
    for r in pool:
        by_stratum[stratum_key(r.get("fonte", ""), r.get("data", ""))].append(r)

    targets = allocate_strata(by_stratum, min(n_total, len(pool)))
    rng = random.Random(seed)
    selected: list[dict[str, str]] = []
    per_stratum: dict[str, list[str]] = {}

    for st, k in sorted(targets.items()):
        items = by_stratum.get(st, [])
        if not items or k <= 0:
            continue
        pick = rng.sample(items, k)
        ids = [x.get("id", x.get("news_id", "")) for x in pick]
        per_stratum[st] = ids
        selected.extend(pick)

    ids_all = [r.get("id", r.get("news_id", "")) for r in selected]
    return {
        "n_requested": n_total,
        "n_selected": len(selected),
        "seed": seed,
        "population_n_eligible": len(pool),
        "population_sha256": population_sha256([r.get("id", "") for r in pool]),
        "per_stratum_counts": {k: len(v) for k, v in per_stratum.items()},
        "news_ids": ids_all,
        "exclude_ids_count": len(exclude),
    }


def write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")