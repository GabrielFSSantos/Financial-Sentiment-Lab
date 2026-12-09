"""Evidência temporal transportada pela descoberta complementar (índice externo)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

PUBLICATION_INDEX_DATE_KINDS = frozenset({"publication_date"})
NON_PUBLICATION_DATE_KINDS = frozenset(
    {
        "index_date",
        "issue_date",
        "signature_date",
        "effective_date",
        "upload_date",
        "retrieval_date",
        "unknown_date",
    },
)


@dataclass(frozen=True)
class ComplementaryIndexEvidence:
    """Hipótese de data vinda do manifesto; não é prova de publicação até confirmação na página."""

    date_iso: str = ""
    date_kind: str = "unknown_date"
    precision: str = "unknown"
    confidence: str = "low"
    evidence_url: str = ""
    title_observed: str = ""
    limitations: str = ""

    def transports_publication_day(self) -> bool:
        kind = (self.date_kind or "unknown_date").strip()
        prec = (self.precision or "").strip().lower()
        iso = (self.date_iso or "").strip()[:10]
        if kind not in PUBLICATION_INDEX_DATE_KINDS:
            return False
        return prec == "day" and len(iso) >= 10


def complementary_index_evidence_from_entry(entry: Mapping[str, Any]) -> ComplementaryIndexEvidence | None:
    block = entry.get("publication_evidence")
    if isinstance(block, dict):
        return ComplementaryIndexEvidence(
            date_iso=str(block.get("date_iso") or block.get("observed_date") or "")[:10],
            date_kind=str(block.get("date_kind") or "unknown_date").strip(),
            precision=str(block.get("precision") or "unknown").strip(),
            confidence=str(block.get("confidence") or "low").strip(),
            evidence_url=str(block.get("evidence_url") or block.get("source_url") or "").strip(),
            title_observed=str(block.get("title_observed") or block.get("title") or "").strip(),
            limitations=str(block.get("limitations") or "").strip(),
        )
    observed = str(entry.get("observed_date") or entry.get("published") or "").strip()[:10]
    kind = str(entry.get("date_kind") or "").strip()
    if observed and len(observed) >= 10 and kind in PUBLICATION_INDEX_DATE_KINDS:
        return ComplementaryIndexEvidence(
            date_iso=observed,
            date_kind=kind,
            precision=str(entry.get("date_precision") or "day").strip(),
            confidence=str(entry.get("date_confidence") or "medium").strip(),
            evidence_url=str(entry.get("evidence_url") or "").strip(),
            title_observed=str(entry.get("observed_title") or entry.get("title") or "").strip(),
            limitations=str(entry.get("limitations") or "").strip(),
        )
    return None