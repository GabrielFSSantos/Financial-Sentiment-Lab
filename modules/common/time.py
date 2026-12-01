"""Utilitários de tempo compatíveis com Python 3.10+."""

from __future__ import annotations

from datetime import datetime, timezone

# datetime.UTC existe só a partir do 3.11
UTC = timezone.utc


def utc_now() -> datetime:
    """Instante atual em UTC."""
    return datetime.now(UTC)