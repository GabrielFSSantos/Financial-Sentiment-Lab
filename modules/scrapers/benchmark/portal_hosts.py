"""Domínios legítimos de portais jornalísticos (hostname)."""

from __future__ import annotations

from urllib.parse import urlparse

PORTAL_SITE_KEYS: dict[str, str] = {
    "g1_economia": "g1",
    "infomoney": "infomoney",
    "money_times": "money_times",
    "valor": "valor",
    "exame": "exame",
}

PORTAL_HOST_SUFFIXES: dict[str, tuple[str, ...]] = {
    "g1": ("g1.globo.com",),
    "infomoney": ("infomoney.com.br", "www.infomoney.com.br"),
    "money_times": ("moneytimes.com.br", "www.moneytimes.com.br"),
    "valor": ("valor.globo.com", "valorinveste.globo.com"),
    "exame": ("exame.com", "www.exame.com"),
}


def hostname_of(url: str) -> str:
    host = (urlparse(url).hostname or "").lower()
    return host.removeprefix("www.")


def portal_key_for_url(url: str) -> str | None:
    host = hostname_of(url)
    if not host:
        return None
    for portal, suffixes in PORTAL_HOST_SUFFIXES.items():
        for suffix in suffixes:
            s = suffix.removeprefix("www.")
            if host == s or host.endswith("." + s):
                return portal
    return None


def url_matches_portal(url: str, portal: str) -> bool:
    return portal_key_for_url(url) == portal