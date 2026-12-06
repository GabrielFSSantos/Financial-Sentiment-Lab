"""Estados rastreáveis de tentativa de coleta (DR-034)."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any, Mapping


class ScrapeOutcome(str, Enum):
    DISCOVERED = "discovered"
    FETCH_SUCCESS = "fetch_success"
    FETCH_TIMEOUT = "fetch_timeout"
    FETCH_ERROR = "fetch_error"
    ACCESS_RESTRICTED = "access_restricted"
    NOT_FOUND = "not_found"
    SHELL_NO_CONTENT = "shell_no_content"
    LISTING_CARD = "listing_card"
    BODY_MISSING = "body_missing"
    TITLE_ONLY = "title_only"
    PARTIAL_BODY = "partial_body"
    EXTRACTION_SUCCESS = "extraction_success"
    QUALITY_REJECTED = "quality_rejected"
    ENTITY_NOT_FOUND = "entity_not_found"
    ENTITY_NOT_SUBSTANTIVE = "entity_not_substantive"
    DUPLICATE = "duplicate"
    DATE_OUT_OF_SCOPE = "date_out_of_scope"
    DATE_UNRESOLVED = "date_unresolved"
    ELIGIBLE = "eligible"
    LIMIT_ARTICLES_REACHED = "limit_articles_reached"
    LIMIT_FETCH_MISSES = "limit_fetch_misses"


@dataclass(frozen=True)
class ScrapeRunMeta:
    """Resumo de parada da rodada (não é tentativa por URL)."""

    site_key: str
    outcome: ScrapeOutcome
    detail: str
    hits_seen: int = 0
    records_eligible: int = 0
    discovery: Mapping[str, Any] | None = None
    url_outcomes: Mapping[str, int] | None = None
    recovery_summary: Mapping[str, int] | None = None

    def to_json(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "site_key": self.site_key,
            "outcome": self.outcome.value,
            "detail": self.detail,
            "hits_seen": self.hits_seen,
            "records_eligible": self.records_eligible,
        }
        if self.discovery:
            payload["discovery"] = dict(self.discovery)
        if self.url_outcomes:
            payload["url_outcomes"] = dict(self.url_outcomes)
        if self.recovery_summary:
            payload["recovery_summary"] = dict(self.recovery_summary)
        return payload


@dataclass
class ScrapeAttempt:
    url: str
    site_key: str
    outcome: ScrapeOutcome
    record_id: str | None = None
    query: str | None = None
    detail: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    def to_json(self) -> dict[str, Any]:
        d = asdict(self)
        d["outcome"] = self.outcome.value
        return d

    @property
    def is_operational_failure(self) -> bool:
        return self.outcome in {
            ScrapeOutcome.FETCH_TIMEOUT,
            ScrapeOutcome.FETCH_ERROR,
            ScrapeOutcome.ACCESS_RESTRICTED,
        }

    @property
    def is_rejection(self) -> bool:
        return self.outcome in {
            ScrapeOutcome.QUALITY_REJECTED,
            ScrapeOutcome.ENTITY_NOT_FOUND,
            ScrapeOutcome.ENTITY_NOT_SUBSTANTIVE,
            ScrapeOutcome.DUPLICATE,
            ScrapeOutcome.DATE_OUT_OF_SCOPE,
        }


def append_url_attempts(path, attempts: list[ScrapeAttempt]) -> None:
    for att in attempts:
        append_attempt_log(path, att.to_json())


def append_attempt_log(path, payload: dict[str, Any]) -> None:
    import json
    from pathlib import Path

    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(payload, ensure_ascii=False) + "\n")