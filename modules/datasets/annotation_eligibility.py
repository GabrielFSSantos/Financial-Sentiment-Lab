"""Elegibilidade de foco Sabesp para anotação humana (regras offline, sem modelo)."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import Literal

from modules.datasets.corpus_quality import QualityAssessment, assess_text

_SABESP_RE = re.compile(r"\b(sabesp|sbsp3)\b", re.IGNORECASE)
_TICKER_LINE_RE = re.compile(r"\b[A-Z]{4}[34]\b")
_WEIGHT_INDEX_RE = re.compile(r"SBSP3\)\s*:\s*[\d,]+%", re.IGNORECASE)

_DIGEST_TITLE = re.compile(
    r"destaque(s)?\s+nos\s+jornais|newsletter|compilado|agregador",
    re.IGNORECASE,
)
_READ_MORE_RE = re.compile(r"leia\s+(mais|também)\s*[:\-]", re.IGNORECASE)
_PORTFOLIO_RE = re.compile(
    r"(um pouco de|pequena (posição|fatia|exposição)|possui).{0,80}\b(sabesp|sbsp3)\b",
    re.IGNORECASE,
)
_WATCHLIST_MARKERS = re.compile(
    r"(carteira|portfólio|portfolio|seleção|selecao|"
    r"novos membros|deixam a seleção|deixam a selecao|"
    r"retirad[ao].{0,40}seleção|substituíd|substituid|"
    r"integra(r)?\s+(o\s+)?portfólio|entra\s+na\s+carteira|"
    r"ações para comprar|recomendad[ao]s?\s+para\s+(compra|venda)|"
    r"renova recomendações)",
    re.IGNORECASE,
)
_TECHNICAL_TRADE_RE = re.compile(
    r"(day\s*trade|swing\s*trade|análise gráfica|analise grafica|analis[te]s?\s+gráficos|"
    r"força relativa|forca relativa|tendências de curt|metodologia gráfica|"
    r"papéis sugeridos para venda são de analistas gráficos|"
    r"pontos? de entrada|preço[- ]alvo|nível de stop|stop\s*loss|"
    r"alvo de R\$|expectativa de ganho.{0,40}\%)",
    re.IGNORECASE,
)
_WATCHLIST_TITLE_RE = re.compile(
    r"(\d+\s+ações|carteira|day\s*trade|lucrar nesta semana|"
    r"recomendad[ao]s?\s+para\s+(compra|venda))",
    re.IGNORECASE,
)
_PRICE_MOVE_NEAR_SABESP_RE = re.compile(
    r"\b(sabesp|sbsp3)\b.{0,120}"
    r"(avanç|avanc|subiu|subiram|caiu|caiu|recuou|valoriz|desempenho).{0,80}(\d+[,.]?\d*\s*%|nos últimos)",
    re.IGNORECASE | re.DOTALL,
)
_SUBSTANTIVE_SABESP_RE = re.compile(
    r"\b(lucro|receita|prejuízo|prejuizo|ebitda|tarifa|reajuste|concessão|concessao|"
    r"dividendo|resultado|arsesp|obras?|"
    r"arrecada|contrato|agência|agencia|"
    r"revisão tarifária|ad referendum|"
    r"manutenção|manutencao|interrupção|interrupcao|abastecimento|pressão|pressao|"
    r"qualidade da água|qualidade da agua|contaminação|contaminacao|vazamento|"
    r"fiscalização|fiscalizacao|multa|autuação|autuacao|greve|negociação|negociacao|"
    r"terceirização|terceirizacao|restabelecimento|hidrômetro|hidrometro)\b",
    re.IGNORECASE,
)
_OPERATIONAL_GREVE_RE = re.compile(
    r"\b(greve|paralisa(ção|cao)|assembleia).{0,120}\b(sabesp|sbsp3)\b|"
    r"\b(sabesp|sbsp3)\b.{0,120}\b(greve|paralisa(ção|cao)|assembleia)",
    re.IGNORECASE | re.DOTALL,
)
_SABESP_CORPORATE_FACT_RE = re.compile(
    r"\b(sabesp|sbsp3)\b.{0,100}\b(investimento|privatiza(ção|cao)|lucro|receita|"
    r"reajuste|tarifa|concessão|concessao|resultado)\b",
    re.IGNORECASE | re.DOTALL,
)
_PEER_TAG_SABESP_RE = re.compile(
    r"(overweight|underweight|consideradas?).{0,160}\b(sabesp|sbsp3)\b|"
    r"\b(sabesp|sbsp3)\b.{0,100}(overweight|underweight|consideradas?)",
    re.IGNORECASE | re.DOTALL,
)
_EARNINGS_TEASER_RE = re.compile(
    r"divulga(m|rão|ram)\s+balanç",
    re.IGNORECASE,
)
_COMPARATOR_RE = re.compile(
    r"(múltiplo|ev/rab|vs\.?|frente a frente|comparador|pares\s*\()",
    re.IGNORECASE,
)

# Título centra outra concessionária/empresa (heurística conservadora)
_OTHER_FOCUS_TITLE = re.compile(
    r"\b(sanepar|sapr\d+|copel|cople\d+|cogna|cogn\d+|light|ligt\d+|"
    r"metrô|metro\b|hpv|agronegócio|copasa|csmg\d+|mogi|semae)\b",
    re.IGNORECASE,
)
_TEASER_HEADLINE_RE = re.compile(
    r"(comprar ou vender|confira por que|saiba por que).{0,120}\b(sabesp|sbsp3)\b",
    re.IGNORECASE,
)
_INDEX_TARIFF_RE = re.compile(
    r"(índice|indice).{0,80}\b(sabesp|sbsp3)\b.{0,120}(reajuste|tarifa|arsesp)",
    re.IGNORECASE,
)

_REASONS = frozenset(
    {
        "target_insufficient_evidence",
        "target_only_related_link",
        "target_only_comparator",
        "target_only_news_digest",
        "target_only_index_component",
        "target_only_portfolio_mention",
        "target_only_watchlist",
        "target_only_technical_trade",
        "target_only_price_move",
        "target_only_earnings_teaser",
        "target_only_incidental_mention",
        "target_only_author_bio",
        "body_missing",
        "title_only",
        "navigation_contamination",
        "unrecoverable_content",
        "duplicate",
    }
)

Status = Literal["keep", "replace", "manual_review"]


@dataclass(frozen=True)
class EligibilityVerdict:
    status: Status
    reason_code: str
    evidence_snippet: str
    flags: tuple[str, ...]
    quality: QualityAssessment

    def as_dict(self) -> dict[str, object]:
        return {
            "status": self.status,
            "reason_code": self.reason_code,
            "evidence_snippet": self.evidence_snippet,
            "flags": list(self.flags),
            "quality": self.quality.as_dict(),
        }


def frozen_text_sha256(titulo: str, noticia: str) -> str:
    payload = f"{titulo}\n---\n{noticia}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _snippet(text: str, needle: str = "sabesp", width: int = 140) -> str:
    low = text.lower()
    idx = low.find(needle)
    if idx < 0:
        idx = low.find("sbsp3")
    if idx < 0:
        return (text[:width] + "…") if len(text) > width else text
    start = max(0, idx - 50)
    end = min(len(text), idx + width)
    chunk = text[start:end].replace("\n", " ")
    return chunk.strip()


def _sabesp_in_title(titulo: str) -> bool:
    return bool(_SABESP_RE.search(titulo or ""))


def _first_sabesp_index(text: str) -> int:
    m = _SABESP_RE.search(text or "")
    return m.start() if m else -1


def _leia_mais_before_main_fact(titulo: str, noticia: str) -> bool:
    if _sabesp_in_title(titulo):
        return False
    body = noticia or ""
    sab_idx = _first_sabesp_index(body)
    if sab_idx < 0:
        return True
    prefix = body[:sab_idx]
    if _READ_MORE_RE.search(prefix):
        return True
    # Chamada curta após "Leia mais" sem parágrafo substantivo sobre Sabesp
    after = body[sab_idx : sab_idx + 200]
    if _READ_MORE_RE.search(body) and len(after.split()) < 35:
        return True
    return False


def _is_index_component(noticia: str) -> bool:
    if _WEIGHT_INDEX_RE.search(noticia or ""):
        tickers = _TICKER_LINE_RE.findall(noticia or "")
        return len(tickers) >= 5
    return False


def _is_news_digest(titulo: str, noticia: str) -> bool:
    if _DIGEST_TITLE.search(titulo or ""):
        return True
    body = noticia or ""
    headlines = re.findall(r"–\s*Money Times|–\s*Valor|–\s*Folha", body)
    if len(headlines) >= 2 and not _sabesp_in_title(titulo):
        sab_mentions = len(_SABESP_RE.findall(body))
        if sab_mentions <= 2 and len(body) < 4000:
            return True
    return False


def _is_comparator(titulo: str, noticia: str) -> bool:
    if _has_substantive_sabesp_fact(titulo, noticia):
        return False
    body = noticia or ""
    if not _SABESP_RE.search(body):
        return False
    if _OTHER_FOCUS_TITLE.search(titulo or "") and _COMPARATOR_RE.search(body):
        if len(_SABESP_RE.findall(body)) <= 3:
            return True
    if re.search(
        r"\b(sabesp|sbsp3)\b.{0,60}(segunda preferência|escolha setorial|lista de)",
        body,
        re.IGNORECASE,
    ):
        return True
    if re.search(
        r"recomenda(ção|coes).{0,200}\b(sabesp|sbsp3)\b",
        f"{titulo}\n{body}",
        re.IGNORECASE | re.DOTALL,
    ):
        if not _has_substantive_sabesp_fact(titulo, noticia):
            if _OTHER_FOCUS_TITLE.search(titulo or ""):
                return True
    return False


_BOILERPLATE_NEAR_SABESP_RE = re.compile(
    r"todo investimento envolve|não há garantia|analistas gráficos|"
    r"tendências de curtíssimo prazo",
    re.IGNORECASE,
)
_ANALOGY_SABESP_RE = re.compile(
    r"(semelhante|similar|parecido).{0,80}\b(sabesp|sbsp3)\b|"
    r"\b(sabesp|sbsp3)\b.{0,60}(comparação|comparador|referência)",
    re.IGNORECASE,
)
_SECTOR_PICK_LIST_RE = re.compile(
    r"(top pick|overweight|underweight|elege|recomenda).{0,300}\b(sabesp|sbsp3)\b",
    re.IGNORECASE | re.DOTALL,
)


def _sabesp_evidence_windows(body: str, trailing: int = 190) -> list[str]:
    if not body:
        return []
    out: list[str] = []
    for m in _SABESP_RE.finditer(body):
        start = max(0, m.start() - 60)
        end = min(len(body), m.end() + trailing)
        out.append(body[start:end])
    return out


def _has_substantive_sabesp_fact(titulo: str, noticia: str) -> bool:
    if _sabesp_in_title(titulo) and not _WATCHLIST_TITLE_RE.search(titulo or ""):
        windows = [titulo + "\n" + (noticia or "")]
    else:
        windows = _sabesp_evidence_windows(noticia or "")
    if not windows:
        return False
    for w in windows:
        if _ANALOGY_SABESP_RE.search(w):
            continue
        if re.search(
            r"privatiza(ção|cao).{0,30}\b(sabesp|sbsp3)\b",
            w,
            re.IGNORECASE,
        ) and re.search(r"semelhante|similar|modelo", w, re.IGNORECASE):
            continue
        if _BOILERPLATE_NEAR_SABESP_RE.search(w) and not _SABESP_CORPORATE_FACT_RE.search(w):
            continue
        for sent in re.split(r"[.!?]\s+", w):
            if not _SABESP_RE.search(sent):
                continue
            if _OPERATIONAL_GREVE_RE.search(sent):
                return True
            if _SABESP_CORPORATE_FACT_RE.search(sent):
                return True
            for m in _SABESP_RE.finditer(sent):
                tail = sent[m.end() : m.end() + 110]
                if _SUBSTANTIVE_SABESP_RE.search(tail):
                    return True
    return False


def _is_analogy_or_sector_pick(titulo: str, noticia: str) -> bool:
    body = noticia or ""
    if not _SABESP_RE.search(body):
        return False
    combined = f"{titulo}\n{body}"
    if not _sabesp_in_title(titulo) and (
        _PEER_TAG_SABESP_RE.search(combined) or _SECTOR_PICK_LIST_RE.search(combined)
    ):
        return True
    if _has_substantive_sabesp_fact(titulo, noticia):
        return False
    if _ANALOGY_SABESP_RE.search(body):
        return True
    if re.search(
        r"setor\s+(de\s+)?(energia|saneamento).{0,200}\b(sabesp|sbsp3)\b",
        body,
        re.IGNORECASE | re.DOTALL,
    ):
        if _OTHER_FOCUS_TITLE.search(titulo or ""):
            return True
    return False


def _is_price_only_highlight(titulo: str, noticia: str) -> bool:
    if _has_substantive_sabesp_fact(titulo, noticia):
        return False
    body = noticia or ""
    if not _SABESP_RE.search(body):
        return False
    if _PRICE_MOVE_NEAR_SABESP_RE.search(body):
        return True
    if re.search(
        r"destaque positivo.{0,80}\b(sabesp|sbsp3)\b",
        body,
        re.IGNORECASE | re.DOTALL,
    ):
        return True
    return False


def _is_technical_trade(titulo: str, noticia: str) -> bool:
    combined = f"{titulo}\n{noticia}"
    if not _SABESP_RE.search(combined):
        return False
    if not _TECHNICAL_TRADE_RE.search(combined):
        return False
    if _has_substantive_sabesp_fact(titulo, noticia):
        return False
    return True


def _is_watchlist_portfolio(titulo: str, noticia: str) -> bool:
    if _has_substantive_sabesp_fact(titulo, noticia):
        return False
    body = noticia or ""
    tit = titulo or ""
    if not _SABESP_RE.search(body):
        return False
    if _WATCHLIST_TITLE_RE.search(tit) or _WATCHLIST_MARKERS.search(body):
        return True
    if _is_portfolio_mention(tit, body):
        return True
    return False


def _is_portfolio_mention(titulo: str, noticia: str) -> bool:
    if _sabesp_in_title(titulo) and not _WATCHLIST_TITLE_RE.search(titulo or ""):
        return False
    return bool(_PORTFOLIO_RE.search(noticia or ""))


def _is_earnings_teaser(titulo: str, noticia: str) -> bool:
    if _sabesp_in_title(titulo):
        return False
    body = noticia or ""
    if not _SABESP_RE.search(body):
        return False
    if _EARNINGS_TEASER_RE.search(body) and "resultado" not in body.lower()[:500]:
        # Sabesp só na lista de quem divulga balanço depois do pregão
        if re.search(r"sabesp.{0,60}balanç", body, re.IGNORECASE):
            return True
        if re.search(
            r"(porto|sabesp).{0,40}divulgam balanços",
            body,
            re.IGNORECASE,
        ):
            return True
    if re.search(
        r"depois do fechamento.{0,120}resultados?.{0,200}\bsabesp\b",
        body,
        re.IGNORECASE | re.DOTALL,
    ):
        if not re.search(r"sabesp.{0,200}(lucro|receita|ebitda|prejuízo)", body, re.IGNORECASE):
            return True
    if re.search(r"\bsabesp \(sbsp3\), entre outros\b", body, re.IGNORECASE):
        return True
    return False


def _is_author_bio(titulo: str, noticia: str) -> bool:
    if _sabesp_in_title(titulo):
        return False
    body = noticia or ""
    if re.search(r"(entre\s+\d{4}\s+e\s+\d{4}|de\s+\d{4}\s+a\s+\d{4}).{0,40}sabesp", body, re.IGNORECASE):
        return True
    if re.search(r"trabalhou.{0,30}sabesp|ex-ceo.{0,200}sabesp", body, re.IGNORECASE):
        return True
    return False


def _is_regulatory_index_reference(titulo: str, noticia: str) -> bool:
    """Reajuste local indexado à Sabesp sem fato sobre a concessionária."""
    if _sabesp_in_title(titulo):
        return False
    body = noticia or ""
    tit_low = (titulo or "").lower()
    if re.search(r"\b(semae|mogi|conta de água)\b", tit_low):
        if re.search(
            r"índice de correção.{0,120}\b(sabesp|sbsp3)\b",
            body,
            re.IGNORECASE,
        ):
            return True
    if not _OTHER_FOCUS_TITLE.search(titulo or ""):
        return False
    return bool(_INDEX_TARIFF_RE.search(body))


def _is_multi_stock_digest_short_mention(titulo: str, noticia: str) -> bool:
    if _sabesp_in_title(titulo):
        return False
    body = noticia or ""
    if len(_SABESP_RE.findall(body)) > 2:
        return False
    tickers = _TICKER_LINE_RE.findall(body)
    if len(tickers) >= 6 and _SABESP_RE.search(body):
        sab_ctx = _snippet(body)
        if len(sab_ctx) < 120:
            return True
    return False


def _is_teaser_headline(titulo: str, noticia: str) -> bool:
    combined = f"{titulo}\n{noticia}"
    if _TEASER_HEADLINE_RE.search(combined):
        return True
    if re.search(
        r"privatização vai ajudar a sabesp",
        combined,
        re.IGNORECASE,
    ):
        return True
    return False


def _is_enumeration_only(titulo: str, noticia: str) -> bool:
    if _sabesp_in_title(titulo):
        return False
    body = noticia or ""
    if not _SABESP_RE.search(body):
        return False
    if re.search(
        r"(privatiza(ção|cao)|leilão|projetos futuros).{0,120}sabesp",
        body,
        re.IGNORECASE,
    ):
        mentions = len(_SABESP_RE.findall(body))
        if mentions == 1 and len(body) < 3500:
            return True
    if re.search(
        r"greve.{0,120}\b(sabesp|sbsp3)\b|\b(sabesp|sbsp3)\b.{0,80}greve",
        body,
        re.IGNORECASE,
    ):
        if not _has_substantive_sabesp_fact(titulo, noticia):
            return True
    if re.search(r"greve.{0,80}(metrô|metro|cptm).{0,120}sabesp", body, re.IGNORECASE):
        if not _has_substantive_sabesp_fact(titulo, noticia):
            return True
    return False


def _map_quality_to_reason(q: QualityAssessment) -> str:
    if "title_only" in q.flags:
        return "title_only"
    if "body_missing" in q.flags:
        return "body_missing"
    if "likely_navigation" in q.flags:
        return "navigation_contamination"
    return "unrecoverable_content"


def assess_annotation_focus(
    titulo: str,
    noticia: str,
    *,
    fonte: str = "",
    url: str = "",
    status_link_acesso: str = "",
) -> EligibilityVerdict:
    """Julga se a notícia é avaliável para impacto econômico-financeiro à Sabesp."""
    q = assess_text(titulo, noticia, fonte=fonte, url=url, status_link_acesso=status_link_acesso)
    flags: list[str] = list(q.flags)
    body = noticia or ""
    tit = titulo or ""

    if not q.evaluable_for_annotation:
        reason = _map_quality_to_reason(q)
        return EligibilityVerdict(
            status="replace",
            reason_code=reason,
            evidence_snippet=_snippet(body or tit),
            flags=tuple(flags),
            quality=q,
        )

    checks: list[tuple[str, bool]] = [
        ("target_only_news_digest", _is_news_digest(tit, body)),
        ("target_only_related_link", _leia_mais_before_main_fact(tit, body)),
        ("target_only_index_component", _is_index_component(body)),
        ("target_only_technical_trade", _is_technical_trade(tit, body)),
        ("target_only_watchlist", _is_watchlist_portfolio(tit, body)),
        ("target_only_price_move", _is_price_only_highlight(tit, body)),
        ("target_only_comparator", _is_comparator(tit, body)),
        ("target_only_comparator", _is_analogy_or_sector_pick(tit, body)),
        ("target_only_portfolio_mention", _is_portfolio_mention(tit, body)),
        ("target_only_earnings_teaser", _is_earnings_teaser(tit, body)),
        ("target_only_author_bio", _is_author_bio(tit, body)),
        ("target_only_incidental_mention", _is_regulatory_index_reference(tit, body)),
        ("target_only_incidental_mention", _is_multi_stock_digest_short_mention(tit, body)),
        ("target_only_news_digest", _is_teaser_headline(tit, body)),
        ("target_only_incidental_mention", _is_enumeration_only(tit, body)),
    ]

    for reason, hit in checks:
        if hit:
            flags.append(reason)
            return EligibilityVerdict(
                status="replace",
                reason_code=reason,
                evidence_snippet=_snippet(body),
                flags=tuple(flags),
                quality=q,
            )

    if not _sabesp_in_title(tit) and not _has_substantive_sabesp_fact(tit, body):
        mentions = len(_SABESP_RE.findall(body))
        if mentions <= 2 and len(body) > 600:
            flags.append("low_target_density")
            return EligibilityVerdict(
                status="replace",
                reason_code="target_insufficient_evidence",
                evidence_snippet=_snippet(body),
                flags=tuple(flags),
                quality=q,
            )

    return EligibilityVerdict(
        status="keep",
        reason_code="keep",
        evidence_snippet=_snippet(body),
        flags=tuple(flags),
        quality=q,
    )


def campaign_status(verdict: EligibilityVerdict) -> Literal["keep", "replace"]:
    """Status para publicação: manual_review tratado como replace (conservador)."""
    if verdict.status == "keep":
        return "keep"
    return "replace"


def is_pool_eligible(titulo: str, noticia: str, **kwargs: object) -> bool:
    """Candidato a substituição: keep após foco + qualidade."""
    v = assess_annotation_focus(titulo, noticia, **kwargs)  # type: ignore[arg-type]
    return campaign_status(v) == "keep"