"""Contagens por camada lógica do corpus (DR-033)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from modules.datasets.annotation_eligibility import assess_annotation_focus, campaign_status
from modules.datasets.annotation_sampling import entity_eligible_rows
from modules.datasets.corpus_quality import assess_text
@dataclass(frozen=True)
class LayerCounts:
    n_strict: int
    n_quality_evaluable: int
    n_entity_eligible: int
    n_entity_eligible_blocks_excluded: int
    n_annotation_population: int
    exclude_blocks_n: int
    exclude_holdout_n: int

    def to_dict(self) -> dict[str, int]:
        return {
            "n_strict": self.n_strict,
            "n_quality_evaluable": self.n_quality_evaluable,
            "n_entity_eligible": self.n_entity_eligible,
            "n_iti_entity_eligible": self.n_entity_eligible_blocks_excluded,
            "n_annotation_population": self.n_annotation_population,
            "exclude_blocks_n": self.exclude_blocks_n,
            "exclude_holdout_n": self.exclude_holdout_n,
        }


def build_layer_counts(
    rows: list[dict[str, str]],
    *,
    blocks_only: frozenset[str],
    holdout: frozenset[str],
) -> LayerCounts:
    n_strict = len(rows)
    n_quality = 0
    n_entity = 0
    for r in rows:
        q = assess_text(
            r.get("titulo", ""),
            r.get("noticia", ""),
            fonte=r.get("fonte", ""),
            url=r.get("url", ""),
        )
        if not q.evaluable_for_annotation:
            continue
        n_quality += 1
        v = assess_annotation_focus(
            r.get("titulo", ""),
            r.get("noticia", ""),
            fonte=r.get("fonte", ""),
            url=r.get("url", ""),
        )
        if campaign_status(v) == "keep":
            n_entity += 1
    iti_pool = entity_eligible_rows(rows, exclude_ids=blocks_only)
    annot_pool = entity_eligible_rows(rows, exclude_ids=blocks_only | holdout)
    return LayerCounts(
        n_strict=n_strict,
        n_quality_evaluable=n_quality,
        n_entity_eligible=n_entity,
        n_entity_eligible_blocks_excluded=len(iti_pool),
        n_annotation_population=len(annot_pool),
        exclude_blocks_n=len(blocks_only),
        exclude_holdout_n=len(holdout),
    )


def ids_from_rows(rows: Iterable[dict[str, str]]) -> list[str]:
    return [r["id"] for r in rows if r.get("id")]