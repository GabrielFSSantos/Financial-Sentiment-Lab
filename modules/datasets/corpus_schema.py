"""Esquema canônico do corpus (extensão futura) com export compatível 9 colunas."""

from __future__ import annotations

# CSV histórico strict (L2)
LEGACY_STRICT_COLUMNS = (
    "id",
    "data",
    "empresa",
    "setor",
    "ticker",
    "titulo",
    "noticia",
    "fonte",
    "url",
)

QUALITY_RULES_VERSION = "corpus_quality_dr022_v2_20261201"
ELIGIBILITY_RULES_VERSION = "annotation_eligibility_v4_20261201"